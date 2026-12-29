-- One window for lists, questions and choices.
--   Menu.show(src, { title = 'Smith', text = 'What do you need?', rows = { { id = 'axe', title = 'Axe', plate = '$40', button = 'Buy' } } }, pick)
--   pick(src, id, value) returns what is shown next: a new table, true (nothing changes), nil (the window closes); a second
--   value is a text for the player, a third one is true for good news.
-- A row: id, title, text, plate ("$40"), bar (0 to 1), button (default "Choose"; false: only to read), off = 'why not',
--   ask = { max = 50 } for a number or { text = true, max = 24 } for words; tone = 'go' or 'stop'. Without a title it is one wide button.
-- More fields: tabs = { { id = 'day', label = 'Today' } }, tab = 'day' (pressing one calls pick with its id), empty = 'text without rows'.
-- With coords the player has to stay there: Menu.show(src, data, pick, { coords = place, distance = 3.0 })
Menu = {}

---@class MenuRow
---@field id string|integer?
---@field title string?
---@field text string?
---@field plate string?
---@field bar number?
---@field button string|false?
---@field off string?
---@field ask { max: integer, min: integer?, value: any?, text: boolean?, label: string? }?
---@field tone 'go'|'stop'|nil

---@class MenuData
---@field title string
---@field text string?
---@field tabs { id: string, label: string }[]?
---@field tab string?
---@field rows MenuRow[]
---@field empty string?

---@alias Pick fun(src: integer, id: string|integer, value: any): MenuData|true|nil, string?, boolean?

local open = {} ---@type table<integer, { token: integer, data: MenuData, pick: Pick, at: table?, busy: boolean? }>
local count = 0

---@param src integer
---@param data MenuData
---@param pick Pick
---@param at { coords: vector3, distance: number?, bucket: integer|false|nil }?
function Menu.show(src, data, pick, at)
    count = count + 1
    open[src] = { token = count, data = data, pick = pick, at = at }
    TriggerClientEvent('{{name}}:menu', src, count, data)
end

---@param src integer
function Menu.close(src)
    local mine = open[src]
    if not mine then return end
    open[src] = nil
    TriggerClientEvent('{{name}}:menu', src, mine.token, false)
end

---What a press may be: a row or tab that was offered, with a value inside its limits.
---@param data MenuData
---@param id any
---@param value any
---@return boolean ok
---@return any value
function Menu.allowed(data, id, value)
    for _, tab in ipairs(data.tabs or {}) do
        if tab.id == id then return true end
    end
    for _, row in ipairs(data.rows) do
        if row.id ~= nil and row.id == id then
            if row.off or row.button == false then return false end
            if not row.ask then return true end
            if not row.ask.text then
                value = Guard.int(value, row.ask.min or 1, row.ask.max)
                return value ~= nil, value
            end
            if type(value) ~= 'string' or not utf8.len(value) then return false end
            value = value:gsub('%c', ' '):match('^%s*(.-)%s*$')
            return utf8.len(value) >= (row.ask.min or 1) and utf8.len(value) <= row.ask.max, value
        end
    end
    return false
end

RegisterNetEvent('{{name}}:menuPick', function(token, id, value)
    local src = source
    local mine = open[src]
    if not mine or mine.token ~= token or mine.busy or not Guard.allow(src, 'menu', 5, 8) then return end
    if mine.at and not Guard.near(src, mine.at.coords, mine.at.distance or 3.0, mine.at.bucket) then return Menu.close(src) end
    local ok, clean = Menu.allowed(mine.data, id, value)
    if not ok then return end

    mine.busy = true
    local done, data, text, good = pcall(mine.pick, src, id, clean)
    mine.busy = nil
    if not done then print(('^1menu %s: %s^7'):format(mine.data.title, data)) end
    if text and text ~= '' then TriggerClientEvent('ox_lib:notify', src, { description = text, type = good and 'success' or 'inform' }) end
    if open[src] ~= mine then return end -- closed meanwhile, or pick opened another one
    if not done or not data then return Menu.close(src) end
    if type(data) == 'table' then
        mine.data = data
        TriggerClientEvent('{{name}}:menu', src, token, data)
    end
end)

RegisterNetEvent('{{name}}:menuClosed', function(token)
    if open[source] and open[source].token == token then open[source] = nil end
end)

AddEventHandler('playerDropped', function() open[source] = nil end)
