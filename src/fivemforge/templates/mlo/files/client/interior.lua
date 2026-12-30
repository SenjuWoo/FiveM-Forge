local DOORS <const>, SETS <const> = Interior.name .. ':doors', Interior.name .. ':sets'

---@param locked boolean[] one per door, as the server keeps it
local function applyDoors(locked)
    for i = 1, #Interior.doors do
        local leaves = Interior.doors[i].leaves
        for l = 1, #leaves do
            if locked[i] then DoorSystemSetOpenRatio(leaves[l].hash, 0.0, false, false) end
            DoorSystemSetDoorState(leaves[l].hash, locked[i] and 1 or 0, false, true)
        end
    end
end

local initial = {}
for i = 1, #Interior.doors do
    initial[i] = Interior.doors[i].locked
    local leaves = Interior.doors[i].leaves
    for l = 1, #leaves do
        local leaf = leaves[l]
        AddDoorToSystem(leaf.hash, leaf.model, leaf.coords.x, leaf.coords.y, leaf.coords.z, false, false, false)
    end
end
applyDoors(GlobalState[DOORS] or initial)

AddStateBagChangeHandler(DOORS, 'global', function(_, _, locked)
    if locked then applyDoors(locked) end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end

    for i = 1, #Interior.doors do
        local leaves = Interior.doors[i].leaves
        for l = 1, #leaves do RemoveDoorFromSystem(leaves[l].hash) end
    end
end)

local function findInterior()
    return GetInteriorAtCoords(Interior.coords.x, Interior.coords.y, Interior.coords.z)
end

---@param interior integer
---@param active boolean[] one per entity set
local function applySets(interior, active)
    for i = 1, #Interior.sets do
        if active[i] then
            ActivateInteriorEntitySet(interior, Interior.sets[i].name)
        else
            DeactivateInteriorEntitySet(interior, Interior.sets[i].name)
        end
    end
    RefreshInterior(interior)
end

if #Interior.sets > 0 then
    AddStateBagChangeHandler(SETS, 'global', function(_, _, active)
        local interior = active and findInterior() or 0
        if interior ~= 0 then applySets(interior, active) end
    end)

    -- An interior that was streamed out comes back with its default sets, so the state is applied whenever it appears.
    CreateThread(function()
        local seen = 0
        while true do
            local interior = findInterior()
            if interior ~= seen then
                seen = interior
                if interior ~= 0 and GlobalState[SETS] then applySets(interior, GlobalState[SETS]) end
            end
            Wait(1000)
        end
    end)
end

---Holds the player at a place until there is ground to stand on: the floor of an interior does not exist before it is loaded.
---@param ped integer
---@param target vector3|vector4
---@param inside boolean
---@return boolean ready
local function hold(ped, target, inside)
    SetEntityCoordsNoOffset(ped, target.x, target.y, target.z, false, false, false)

    local limit = GetGameTimer() + 10000
    repeat
        RequestCollisionAtCoord(target.x, target.y, target.z)
        Wait(50)
        local interior = inside and findInterior() or 0
        if HasCollisionLoadedAroundEntity(ped) and (not inside or interior ~= 0 and IsInteriorReady(interior)) then return true end
    until GetGameTimer() > limit
    return false
end

local moving = false

RegisterNetEvent(Interior.name .. ':go', function(inside)
    if moving then return end
    moving = true

    local ped = PlayerPedId()
    local from = GetEntityCoords(ped)
    DoScreenFadeOut(200)
    Wait(250)
    FreezeEntityPosition(ped, true)
    if not hold(ped, inside and Interior.coords or Interior.entrance, inside) then
        print(('%s: no floor after 10 seconds, the player goes back'):format(Interior.name))
        hold(ped, from, false)
    elseif not inside then
        SetEntityHeading(ped, Interior.entrance.w)
    end
    FreezeEntityPosition(ped, false)
    DoScreenFadeIn(300)
    moving = false
end)

if Interior.teleport then -- no doorway leads outside: a key press at the entrance and at the arrival point does it
    local OPEN <const> = 38 -- INPUT_PICKUP, the E key
    local HELP <const> = Interior.name .. '_USE'
    AddTextEntry(HELP, '~INPUT_PICKUP~ Use the door')

    CreateThread(function()
        while true do
            local here = GetEntityCoords(PlayerPedId())
            local away = math.min(#(here - Interior.entrance.xyz), #(here - Interior.coords))
            if away < 1.5 and not moving then
                DisplayHelpTextThisFrame(HELP, false)
                if IsControlJustPressed(0, OPEN) then TriggerServerEvent(Interior.name .. ':use') end
            end
            Wait(away < 3.0 and 0 or 500)
        end
    end)
end

if Interior.lifts then -- the key takes a player to the next floor of the lift, after the last one to the first again
    local RIDE <const> = 38 -- INPUT_PICKUP, the E key
    local HINT <const> = Interior.name .. '_LIFT'
    AddTextEntry(HINT, '~INPUT_PICKUP~ ~a~')

    local function nearest(here)
        local best, stops, at = math.huge, nil, nil
        for i = 1, #Interior.lifts do
            for s = 1, #Interior.lifts[i] do
                local away = #(here - Interior.lifts[i][s].coords)
                if away < best then best, stops, at = away, Interior.lifts[i], s end
            end
        end
        return best, stops, at
    end

    CreateThread(function()
        while true do
            local ped = PlayerPedId()
            local away, stops, at = nearest(GetEntityCoords(ped))
            if away < 1.3 and not moving then
                local goal = stops[at % #stops + 1]
                BeginTextCommandDisplayHelp(HINT)
                AddTextComponentSubstringPlayerName(goal.name)
                EndTextCommandDisplayHelp(0, false, false, -1)
                if IsControlJustPressed(0, RIDE) then
                    moving = true
                    DoScreenFadeOut(200)
                    Wait(600)
                    SetEntityCoordsNoOffset(ped, goal.coords.x, goal.coords.y, goal.coords.z, false, false, false)
                    Wait(400)
                    DoScreenFadeIn(300)
                    moving = false
                end
            end
            Wait(away < 3.0 and 0 or 500)
        end
    end)
end
