-- Walking styles. The choice is kept on the player's computer and set again after a change of character.
local STORE = 'walk'

local sets = {} ---@type table<string, string>
for _, walk in ipairs(Config.Walks) do sets[walk.id] = walk.set end

local chosen = GetResourceKvpString(STORE)
local worn ---@type integer? the ped that has it

local function apply()
    local ped, set = PlayerPedId(), sets[chosen]
    worn = ped
    if not set then return ResetPedMovementClipset(ped, 0.25) end

    RequestClipSet(set)
    local till = GetGameTimer() + 5000
    while not HasClipSetLoaded(set) do
        if GetGameTimer() > till then return end
        Wait(0)
    end
    SetPedMovementClipset(ped, set, 0.25)
    RemoveClipSet(set)
end

---@param id string? an id of Config.Walks; anything else is the normal way to walk
function Emotes.walk(id)
    chosen = sets[id] and id or nil
    if chosen then SetResourceKvp(STORE, chosen) else DeleteResourceKvp(STORE) end
    apply()
end
exports('walk', function(id) Emotes.walk(id) end)

---@return string? id
function Emotes.walking() return chosen end

RegisterCommand('walk', function(_, args) Emotes.walk(args[1]) end, false)
TriggerEvent('chat:addSuggestion', '/walk', locale('walk_help'), { { name = locale('walk_value'), help = locale('walk_value_help') } })

CreateThread(function()
    while true do
        if chosen and PlayerPedId() ~= worn then apply() end
        Wait(1000)
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    if chosen then ResetPedMovementClipset(PlayerPedId(), 0.0) end
    TriggerEvent('chat:removeSuggestion', '/walk')
end)
