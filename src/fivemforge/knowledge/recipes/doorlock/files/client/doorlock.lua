local COMMAND <const> = '{{ident}}_door'
local HELP <const> = '{{NAME}}_DOOR'
local LOCKED <const>, UNLOCKED <const>, CLOSED_NOW <const> = 1, 0, 6 -- states of DoorSystemSetDoorState
local current ---@type string? the door the player stands at

---@param id string
---@param part integer
---@return integer
local function hash(id, part)
    return joaat(('{{name}}_%s_%d'):format(id, part))
end

---@param id string
---@param locked boolean
local function apply(id, locked)
    for part in ipairs(Doors[id].parts) do
        if locked then DoorSystemSetDoorState(hash(id, part), CLOSED_NOW, false, false) end -- an open door swings shut first
        DoorSystemSetDoorState(hash(id, part), locked and LOCKED or UNLOCKED, false, false)
    end
end

for id, door in pairs(Doors) do
    for part, leaf in ipairs(door.parts) do
        AddDoorToSystem(hash(id, part), joaat(leaf.model), leaf.coords.x, leaf.coords.y, leaf.coords.z, false, false, false)
    end
    local state = GlobalState[DoorKey(id)]
    if state == nil then state = door.locked end
    apply(id, state)
    AddStateBagChangeHandler(DoorKey(id), 'global', function(_, _, locked)
        if locked ~= nil then apply(id, locked) end
    end)
end

AddTextEntry(HELP, ('~a~~n~~INPUT_%08X~ ~a~'):format(joaat('+' .. COMMAND) & 0xFFFFFFFF))

---@param id string
local function showHelp(id)
    local locked = GlobalState[DoorKey(id)]
    BeginTextCommandDisplayHelp(HELP)
    AddTextComponentSubstringPlayerName(('%s: %s'):format(Doors[id].label, locked and 'locked' or 'open'))
    AddTextComponentSubstringPlayerName(locked and 'unlock' or 'lock')
    EndTextCommandDisplayHelp(0, false, false, -1)
end

CreateThread(function()
    while true do
        local here, nearest, distance = GetEntityCoords(PlayerPedId()), nil, math.huge
        for id, door in pairs(Doors) do
            local away = #(here - door.coords)
            if away <= door.distance and away < distance then nearest, distance = id, away end
        end
        current = nearest
        if current then showHelp(current) end
        Wait(current and 0 or 400)
    end
end)

RegisterCommand('+' .. COMMAND, function()
    if current and not IsPauseMenuActive() and not IsNuiFocused() then TriggerServerEvent('{{name}}:toggleDoor', current) end
end, false)
RegisterCommand('-' .. COMMAND, function() end, false)
RegisterKeyMapping('+' .. COMMAND, 'Lock or unlock a door', 'keyboard', 'E')

RegisterNetEvent('{{name}}:doorDenied', function()
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName('You have no key for this door.')
    EndTextCommandThefeedPostTicker(false, true)
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for id, door in pairs(Doors) do
        for part in ipairs(door.parts) do RemoveDoorFromSystem(hash(id, part)) end
    end
end)
