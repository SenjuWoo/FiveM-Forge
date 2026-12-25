Selection = {}

local camera
local pageReady = false

local function texts()
    local list = {}
    for key, text in pairs(lib.getLocales()) do
        if key:find('^ui_') then list[key:sub(4)] = text end
    end
    return list
end

---@param reason string
local function explain(reason)
    if reason == 'bad_name' then return locale('error_bad_name', Config.NameLength.min, Config.NameLength.max) end
    if reason == 'bad_birth_date' then return locale('error_bad_birth_date', Config.BirthYears.min, Config.BirthYears.max) end
    if reason == 'bad_gender' or reason == 'no_slot' or reason == 'refused' then return locale('error_' .. reason) end
    return locale('error_other')
end

local function close()
    SetNuiFocus(false, false)
    SendNUIMessage({ action = 'close' })
    if not camera then return end

    RenderScriptCams(false, false, 0, true, false)
    DestroyCam(camera, false)
    camera = nil
end

---@param characters table[]
function Selection.open(characters)
    local at, view = Config.Selection.ped, Config.Selection.camera
    if not IsScreenFadedOut() then DoScreenFadeOut(0) end
    Character.setModel(characters[1] and characters[1].gender or 'male')
    FreezeEntityPosition(PlayerPedId(), true)
    Character.place(at)

    camera = CreateCamWithParams('DEFAULT_SCRIPTED_CAMERA', view.x, view.y, view.z, 0.0, 0.0, view.w, 40.0, false, 2)
    SetCamActive(camera, true)
    RenderScriptCams(true, false, 0, true, false)

    while not pageReady do Wait(50) end
    ShutdownLoadingScreen()
    ShutdownLoadingScreenNui()
    SendNUIMessage({
        action = 'open',
        characters = characters,
        slots = Config.Slots,
        nameLength = Config.NameLength.max,
        years = Config.BirthYears,
        texts = texts(),
    })
    SetNuiFocus(true, true)
    DoScreenFadeIn(500)
end

RegisterNUICallback('ready', function(_, cb)
    pageReady = true
    cb(true)
end)

RegisterNUICallback('preview', function(gender, cb)
    if Config.Models[gender] then
        Character.setModel(gender)
        FreezeEntityPosition(PlayerPedId(), true)
    end
    cb(true)
end)

RegisterNUICallback('create', function(input, cb)
    local characters, id = lib.callback.await('{{name}}:create', false, input)
    cb(characters and { characters = characters, selected = id } or { error = explain(id) })
end)

RegisterNUICallback('delete', function(id, cb)
    local characters, reason = lib.callback.await('{{name}}:delete', false, id)
    cb(characters and { characters = characters } or { error = explain(reason) })
end)

RegisterNUICallback('play', function(id, cb)
    local character, at = lib.callback.await('{{name}}:select', false, id)
    if not character then return cb({ error = explain(at) }) end

    cb({ done = true })
    DoScreenFadeOut(500)
    Wait(500)
    close()
    Character.spawn(character, at)
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() or not camera then return end
    close()
    FreezeEntityPosition(PlayerPedId(), false)
end)
