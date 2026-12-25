-- Choose or create, then the look, then the place, then the world. The server confirms every step.
local asking ---@type table? what the page shows until the player has answered
local characters = {} ---@type Character[]
local previews = 0
local running = false
local leaving = false -- on the way from the stage into the world
--@if framework!=standalone
local undressed = false -- no saved look yet: the editor opens as soon as the player stands in the world
--@end

---@param view table
local function ask(view)
    Page.hide()
    asking = view
    CreateThread(function()
        while asking == view do -- the page closes itself for the pause menu
            if not Page.open then Page.show(view) end
            Wait(250)
        end
    end)
end

local function answered()
    asking = nil
    Page.hide()
end

---@param id any
---@return Character?
local function find(id)
    for _, character in ipairs(characters) do
        if character.id == id then return character end
    end
end

---Shows a character, or the body of a new one. Only the newest call counts: a player clicks faster than models load.
---@param character Character?
---@param gender string?
local function preview(character, gender)
    previews = previews + 1
    local mine = previews
    local model, look
    if character then
        gender = character.gender
        model, look = Core.look(character.id)
    end
    if not model or not IsModelInCdimage(model) then model = Config.Models[gender] or Config.Models.male end

    lib.requestModel(model, 10000)
    if mine ~= previews or not Scene.isOpen() then return SetModelAsNoLongerNeeded(model) end
    Look.wear(model, look)
    Scene.hold()
end

---@param problem string? key of a text
local function choose(problem)
    local list, slots = Core.list()
    characters = list or {}
    pcall(preview, characters[1]) -- a model that does not load must not keep the page away
    ask({
        view = 'choose',
        characters = characters,
        slots = slots,
        problem = not list and 'error_list' or problem,
        canDelete = Config.CanDelete,
--@if framework!=standalone
        nationality = true,
--@end
        nameLength = Config.NameLength,
        birthYears = Config.BirthYears,
    })
    DoScreenFadeIn(500)
end

---@param at vector4
local function begin(at)
    leaving = true
    answered()
    Scene.leave(at)
    running, leaving = false, false
    Core.entered()
--@if framework!=standalone
    if undressed and not running then Look.create() end
--@end
end

--@if framework=standalone
---The server has loaded a character: dress it and choose a place.
local function arrive()
    local arrival = lib.callback.await('{{name}}:arrive', false)
    if not arrival then return choose('error_other') end

    answered()
    pcall(preview, arrival)
    if arrival.undressed then
        DoScreenFadeIn(500)
        local look = Look.create()
        if look then TriggerServerEvent('{{name}}:dress', look) end
        Scene.hold()
    end
    local places = arrival.places
--@else
---The server has loaded a character: choose a place.
---@param created boolean?
local function arrive(created)
    local arrival = lib.callback.await('{{name}}:arrive', false)
    if not arrival then return choose('error_other') end

    answered()
    pcall(preview, arrival)
    undressed = arrival.undressed
    local places = arrival.places
    if created and #places > 1 and places[1].key == 'last' then table.remove(places, 1) end -- the core gives everybody a last place
--@end
    if #places > 1 then
        ask({ view = 'place', places = places })
        return DoScreenFadeIn(500)
    end

    local at = lib.callback.await('{{name}}:spawn', false, places[1].key)
    if at then begin(at) else choose('error_other') end
end

local function start()
    if running then return end
    running = true

    local state = lib.callback.await('{{name}}:enter', false)
    while not state do -- the server or its database is still starting
        Wait(3000)
        state = lib.callback.await('{{name}}:enter', false)
    end
    if state ~= 'choosing' and state ~= 'arriving' then
        running = false
        return
    end
    if GetResourceState('spawnmanager') == 'started' then exports.spawnmanager:setAutoSpawn(false) end

    Scene.enter()
    local stop = GetGameTimer() + 10000
    while not Page.ready and GetGameTimer() < stop do Wait(50) end
    ShutdownLoadingScreen()
    ShutdownLoadingScreenNui()
    if state == 'arriving' then arrive() else choose() end
end

---Tells the page what became of its question.
---@param cb function
---@param ok any
---@param reason string?
---@return any ok
local function reply(cb, ok, reason)
    cb(ok and {} or { error = 'error_' .. (reason or 'other') })
    return ok
end

RegisterNUICallback('preview', function(data, cb)
    cb({})
    if asking then preview(find(data.id), data.gender) end
end)

RegisterNUICallback('reload', function(_, cb)
    cb({})
    if asking then choose() end
end)

RegisterNUICallback('create', function(input, cb)
    if not asking then return reply(cb, false) end
--@if framework=standalone
    if reply(cb, Core.create(input)) then arrive() end
--@else
    if reply(cb, Core.create(input)) then arrive(true) end
--@end
end)

RegisterNUICallback('play', function(data, cb)
    if not asking or not find(data.id) then return reply(cb, false) end
    if reply(cb, Core.play(data.id)) then arrive() end
end)

RegisterNUICallback('delete', function(data, cb)
    if not asking or not Config.CanDelete or not find(data.id) then return reply(cb, false) end
    if reply(cb, Core.delete(data.id)) then choose() end
end)

RegisterNUICallback('place', function(data, cb)
    if not asking or not asking.places then return reply(cb, false) end
    local at = lib.callback.await('{{name}}:spawn', false, data.key)
    if reply(cb, at) then begin(at) end
end)

Core.onLogout(function()
    while leaving do Wait(100) end -- the ground may take seconds to load
    running = false -- also when the logout came while the player was still choosing a place
    start()
end)

CreateThread(function()
    while not NetworkIsSessionStarted() do Wait(50) end
    start()
end)
