local removeActions = {} ---@type (fun())[]

---@param result string? a key in locales/
local function show(result)
    local good = { invoice_paid = true, transferred = true, grade_set = true, fired = true, hired = true }
    if result then lib.notify({ title = Config.Label, description = locale(result), type = good[result] and 'success' or 'error' }) end
end

---@param kind 'deposit'|'withdraw'
local function transfer(kind)
    local input = lib.inputDialog(locale(kind), { { type = 'number', label = locale('amount'), min = 1, required = true } })
    if input then show(lib.callback.await('{{name}}:transfer', false, kind, input[1])) end
end

---@param person { id: string, name: string, grade: integer }
---@param grades { grade: integer, label: string }[]
local function managePerson(person, grades)
    local options = {}
    for _, known in ipairs(grades) do
        options[#options + 1] = {
            title = known.label,
            icon = 'star',
            disabled = known.grade == person.grade,
            onSelect = function() show(lib.callback.await('{{name}}:setGrade', false, person.id, known.grade)) end,
        }
    end
    options[#options + 1] = {
        title = locale('fire'),
        icon = 'user-xmark',
        onSelect = function() show(lib.callback.await('{{name}}:fire', false, person.id)) end,
    }
    lib.registerContext({ id = '{{ident}}_person', title = person.name, menu = '{{ident}}_staff', options = options })
    lib.showContext('{{ident}}_person')
end

local function openBossMenu()
    local data = lib.callback.await('{{name}}:boss', false)
    if not data then return show('refused') end

    local labels, staff, nearby = {}, {}, {}
    for _, known in ipairs(data.grades) do labels[known.grade] = known.label end
    for _, person in ipairs(data.staff) do
        staff[#staff + 1] = {
            title = person.name,
            description = labels[person.grade],
            disabled = not person.below,
            onSelect = function() managePerson(person, data.grades) end,
        }
    end
    for _, player in ipairs(data.nearby) do
        nearby[#nearby + 1] = {
            title = player.name,
            onSelect = function() show(lib.callback.await('{{name}}:hire', false, player.id)) end,
        }
    end

    lib.registerContext({
        { id = '{{ident}}_boss', title = Config.Label, options = {
            { title = locale('balance', data.balance), icon = 'building-columns', readOnly = true },
            { title = locale('deposit'), icon = 'arrow-down', onSelect = function() transfer('deposit') end },
            { title = locale('withdraw'), icon = 'arrow-up', onSelect = function() transfer('withdraw') end },
            { title = locale('staff', #staff), icon = 'users', menu = '{{ident}}_staff' },
            { title = locale('hire', #nearby), icon = 'user-plus', menu = '{{ident}}_hire', disabled = #nearby == 0 },
        } },
        { id = '{{ident}}_staff', title = locale('staff', #staff), menu = '{{ident}}_boss', options = staff },
        { id = '{{ident}}_hire', title = locale('hire', #nearby), menu = '{{ident}}_boss', options = nearby },
    })
    lib.showContext('{{ident}}_boss')
end

---@param job { duty: boolean, boss: boolean }|false|nil
local function setJob(job)
    for _, remove in ipairs(removeActions) do remove() end
    removeActions = {}
    if not job then return end

    removeActions[1] = World.action({
        coords = Config.DutyPoint,
        radius = Config.Distance,
        label = locale(job.duty and 'duty_off' or 'duty_on'),
        icon = 'fa-solid fa-clipboard-user',
        onSelect = function() TriggerServerEvent('{{name}}:duty') end,
    })
    if job.boss then
        removeActions[2] = World.action({
            coords = Config.BossPoint,
            radius = Config.Distance,
            label = locale('boss_menu'),
            icon = 'fa-solid fa-briefcase',
            onSelect = openBossMenu,
        })
    end
end

RegisterNetEvent('{{name}}:job', setJob)

lib.callback.register('{{name}}:ask', function(question, ...)
    local done, answer = pcall(lib.alertDialog, {
        header = Config.Label,
        content = locale(question, ...),
        centered = true,
        cancel = true,
        labels = { confirm = locale('accept'), cancel = locale('decline') },
    }, 30000) -- a dialog that times out raises an error
    return done and answer == 'confirm'
end)

RegisterCommand('{{ident}}_invoice', function()
    local customers = {}
    for _, player in ipairs(lib.getNearbyPlayers(GetEntityCoords(cache.ped), 5.0, false)) do
        local id = GetPlayerServerId(player.id)
        customers[#customers + 1] = { value = tostring(id), label = locale('customer', id) }
    end
    if #customers == 0 then return show('nobody_near') end

    local input = lib.inputDialog(locale('invoice'), {
        { type = 'select', label = locale('invoice_for'), options = customers, default = customers[1].value, required = true },
        { type = 'number', label = locale('amount'), min = 1, required = true },
        { type = 'input', label = locale('reason'), max = 100, required = true },
    })
    if input then show(lib.callback.await('{{name}}:invoice', false, tonumber(input[1]), input[2], input[3])) end
end, false)

World.blip({ coords = Config.Blip.coords, sprite = Config.Blip.sprite, colour = Config.Blip.colour, scale = Config.Blip.scale, label = Config.Label })
CreateThread(function() setJob(lib.callback.await('{{name}}:job', false)) end)
