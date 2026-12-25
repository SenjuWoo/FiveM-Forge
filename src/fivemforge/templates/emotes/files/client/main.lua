-- Plays one emote at a time and ends it when the player cancels, falls, gets into a vehicle or another script takes over.
Emotes = {}

local byId = {} ---@type table<string, table>
for _, emote in ipairs(Config.Emotes) do byId[emote.id] = emote end

local current ---@type { emote: table, dict: string?, clip: string? }?
local blocked = false
local asked ---@type integer? until when the question of another player can be answered

---@param text string
function Emotes.notify(text)
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandThefeedPostTicker(false, false)
end

---@param dict string
---@return boolean
local function load(dict)
    if not DoesAnimDictExist(dict) then
        print(('^3no animation %s^7'):format(dict))
        return false
    end

    RequestAnimDict(dict)
    local till = GetGameTimer() + 5000
    while not HasAnimDictLoaded(dict) do
        if GetGameTimer() > till then return false end
        Wait(0)
    end
    return true
end

---@param ped integer
---@return boolean
local function able(ped)
    return not blocked and not IsPedInAnyVehicle(ped, true) and not IsPedDeadOrDying(ped, true) and not IsPedRagdoll(ped)
        and not IsPedFalling(ped) and not IsPedSwimming(ped)
end

---@param ped integer
---@param play { emote: table, dict: string?, clip: string? }
---@return boolean
local function runs(ped, play)
    if not able(ped) then return false end
    if play.emote.scenario then return IsPedUsingScenario(ped, play.emote.scenario) end
    return IsEntityPlayingAnim(ped, play.dict, play.clip, 3)
end

---@param leaving? boolean the resource ends, and the server clears the props itself
function Emotes.stop(leaving)
    local was = current
    if not was then return end

    current = nil
    local ped = PlayerPedId()
    if was.emote.scenario then ClearPedTasks(ped) else StopAnimTask(ped, was.dict, was.clip, 3.0) end
    if was.emote.prop and not leaving then TriggerServerEvent('{{name}}:prop', false) end
end

---@param emote table an entry of Config.Emotes
---@param part? { dict: string, clip: string } the side of the second player in an emote for two
---@return boolean
local function start(emote, part)
    Emotes.stop()
    if not able(PlayerPedId()) then
        Emotes.notify(locale('not_now'))
        return false
    end

    local mine = { emote = emote, dict = (part or emote).dict, clip = (part or emote).clip }
    current = mine
    if not emote.scenario then
        local loaded = load(mine.dict)
        if current ~= mine then return false end -- cancelled, or another emote began, while it loaded
        if not loaded then
            current = nil
            return false
        end
    end

    local ped = PlayerPedId()
    if emote.scenario then
        TaskStartScenarioInPlace(ped, emote.scenario, 0, true)
    else
        TaskPlayAnim(ped, mine.dict, mine.clip, 4.0, 4.0, -1, emote.flag, 0.0, false, false, false)
        RemoveAnimDict(mine.dict) -- the task keeps what it needs
    end
    if emote.prop then TriggerServerEvent('{{name}}:prop', emote.id) end

    CreateThread(function()
        Wait(500) -- a task starts a moment later
        while current == mine and runs(PlayerPedId(), mine) do Wait(250) end
        if current == mine then Emotes.stop() end
    end)
    return true
end

---@param id string
---@return boolean started for an emote for two: asked
function Emotes.play(id)
    local emote = byId[id]
    if not emote then
        Emotes.notify(locale('unknown', id))
        return false
    end
    if not emote.partner then return start(emote) end

    if not able(PlayerPedId()) then
        Emotes.notify(locale('not_now'))
        return false
    end
    TriggerServerEvent('{{name}}:ask', id)
    return true
end

-- ---- emotes for two --------------------------------------------------------------------------------------------------------

RegisterNetEvent('{{name}}:told', function(key) Emotes.notify(locale(key)) end)

RegisterNetEvent('{{name}}:asked', function(name, id)
    if not byId[id] or not able(PlayerPedId()) then return end

    asked = GetGameTimer() + Config.AskSeconds * 1000
    AddTextEntry('{{ident}}_ask', locale('ask', name, byId[id].label, ('~INPUT_%08X~'):format(joaat('+{{ident}}_yes') & 0xFFFFFFFF)))
    BeginTextCommandDisplayHelp('{{ident}}_ask')
    EndTextCommandDisplayHelp(0, false, true, Config.AskSeconds * 1000)
end)

---The one who was asked steps to the place the two animations are made for; the other one stays.
RegisterNetEvent('{{name}}:together', function(id, with)
    local emote = byId[id]
    if not with then return start(emote) end

    local player = GetPlayerFromServerId(with)
    if player == -1 then return end

    local ped, other, partner = PlayerPedId(), GetPlayerPed(player), emote.partner
    local at = GetOffsetFromEntityInWorldCoords(other, partner.right, partner.front, 0.0)
    SetEntityCoordsNoOffset(ped, at.x, at.y, at.z, false, false, false)
    SetEntityHeading(ped, (GetEntityHeading(other) + partner.heading) % 360)
    start(emote, partner)
end)

RegisterCommand('+{{ident}}_yes', function()
    if not asked or GetGameTimer() > asked then return end
    asked = nil
    ClearHelp(true)
    TriggerServerEvent('{{name}}:yes')
end, false)
RegisterCommand('-{{ident}}_yes', function() end, false)
RegisterKeyMapping('+{{ident}}_yes', locale('key_yes'), 'keyboard', Config.AcceptKey)

-- ---- commands and exports --------------------------------------------------------------------------------------------------

RegisterCommand(Config.Command, function(_, args)
    if args[1] then Emotes.play(args[1]:lower()) else Emotes.stop() end
end, false)
TriggerEvent('chat:addSuggestion', '/' .. Config.Command, locale('command_help'), { { name = locale('command_value'), help = locale('command_value_help') } })

RegisterCommand('{{ident}}_stop', function() Emotes.stop() end, false)
RegisterKeyMapping('{{ident}}_stop', locale('key_stop'), 'keyboard', Config.CancelKey)

exports('play', function(id) return Emotes.play(id) end)
exports('stop', function() Emotes.stop() end)
exports('current', function() return current and current.emote.id end)
-- For handcuffs, a jail or a cutscene: true ends the emote and allows no other until the call with false.
exports('block', function(on)
    blocked = on == true
    if blocked then Emotes.stop() end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    Emotes.stop(true)
    TriggerEvent('chat:removeSuggestion', '/' .. Config.Command)
end)
