-- Dialogs for other client scripts. Each export waits for the player and returns the answer:
--   local yes = exports['{{name}}']:confirm({ title = 'Sell the car?', text = 'You get $4,200.', tone = 'danger' })
--   local form = exports['{{name}}']:input({ title = 'New plate', fields = { { name = 'plate', label = 'Plate', required = true, max = 8 } } })
--   local pick = exports['{{name}}']:choose({ title = 'Garage', options = { { value = 'a', label = 'Blista', text = 'Full tank' } } })
-- Escape, death or the pause menu answer with false (confirm) or nil (input, choose).
local answer ---@type promise? of the dialog on screen
local owner ---@type string? the resource that asked

local TYPES = { text = true, number = true, area = true, select = true, switch = true, range = true }

---@param kind 'confirm'|'input'|'choose'
---@param options table
---@return any
local function ask(kind, options)
    if answer then return nil end -- one at a time; the first one stays

    local data = {}
    for key, value in pairs(options) do data[key] = value end
    data.kind = kind

    local mine = promise.new()
    answer, owner = mine, GetInvokingResource()
    if not Page.show(data, function()
        answer, owner = nil, nil
        mine:resolve({}) -- without a value when the player closed it; the first answer counts
    end) then
        answer, owner = nil, nil
        return nil
    end
    return Citizen.Await(mine).value
end

RegisterNUICallback('answer', function(data, cb)
    cb({})
    if not answer then return end

    answer:resolve({ value = data.value })
    Page.hide()
end)

---@param options { title: string, text: string?, yes: string?, no: string?, tone: 'danger'? }
---@return boolean
exports('confirm', function(options)
    return ask('confirm', options) == true
end)

---@class DialogField
---@field name string the key in the result
---@field label string
---@field type 'text'|'number'|'area'|'select'|'switch'|'range'|nil default text
---@field value string|number|boolean|nil what it starts with
---@field hint string?
---@field required boolean?
---@field min number? the smallest number, or the shortest text
---@field max number? the largest number, or the longest text
---@field step number?
---@field options { value: string, label: string }[]? for select

---@param options { title: string, text: string?, yes: string?, no: string?, fields: DialogField[] }
---@return table<string, any>? values by field name. The server must check them again: a player can send anything
exports('input', function(options)
    for _, field in ipairs(options.fields) do
        if field.type and not TYPES[field.type] then
            error(('field %s: type %s does not exist'):format(field.name, field.type), 2)
        end
    end
    return ask('input', options)
end)

---@param options { title: string, text: string?, options: { value: any, label: string, text: string?, disabled: boolean? }[] }
---@return any value of the chosen option
exports('choose', function(options)
    return ask('choose', options)
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == owner then Page.hide() end
end)

if Config.Demo then
    RegisterCommand('{{ident}}_demo', function()
        local me = exports[GetCurrentResourceName()]
        local pick = me:choose({
            title = 'Vehicle papers',
            options = {
                { value = 'plate', label = 'Order a new plate', text = 'Takes a moment, costs $250' },
                { value = 'sell', label = 'Sell the vehicle', text = 'You get $4,200' },
                { value = 'tow', label = 'Call a tow truck', text = 'Nobody is on duty', disabled = true },
            },
        })
        if pick == 'plate' then
            local form = me:input({
                title = 'New plate',
                fields = {
                    { name = 'plate', label = 'Text on the plate', required = true, min = 2, max = 8, hint = '2 to 8 letters and digits' },
                    { name = 'style', label = 'Style', type = 'select', options = { { value = 'blue', label = 'Blue on white' }, { value = 'yellow', label = 'Yellow on black' } } },
                    { name = 'express', label = 'Express delivery', type = 'switch' },
                },
            })
            print(form and ('plate %s, %s'):format(form.plate, form.style) or 'no plate')
        elseif pick == 'sell' then
            print(me:confirm({ title = 'Sell the vehicle?', text = 'You get $4,200. This cannot be undone.', yes = 'Sell', tone = 'danger' }) and 'sold' or 'kept')
        end
    end, false)
end
