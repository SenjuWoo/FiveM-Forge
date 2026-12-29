-- What a ped does is not synced: whoever controls it gives it its orders, also after control moved to another player.
Orders = {}

local LOOK_MS <const> = 1200
local HOSTILE <const> = joaat('{{NAME}}_HOSTILE')
local PLAYERS <const> = joaat('PLAYER')

local kinds = {} ---@type table<string, fun(ped: integer, order: table): boolean>

---@param kind string
---@param fn fun(ped: integer, order: table): boolean true when the ped has its order; false: try again a moment later
function Orders.add(kind, fn) kinds[kind] = fn end

---@param ped integer
local function deaf(ped) SetBlockingOfNonTemporaryEvents(ped, true) end

Orders.add('wander', function(ped)
    TaskWanderStandard(ped, 10.0, 10)
    return true
end)

---@param ped integer
---@param order table
local function arm(ped, order)
    SetPedRelationshipGroupHash(ped, HOSTILE)
    SetPedFleeAttributes(ped, 0, false)
    SetPedCombatAttributes(ped, 0, true) -- may use cover
    SetPedCombatAttributes(ped, 5, true) -- fights, whatever happens
    SetPedAccuracy(ped, order.accuracy or 30)
    if order.health and GetEntityMaxHealth(ped) ~= order.health then -- only once: the next player who controls him must not heal him
        SetEntityMaxHealth(ped, order.health)
        SetEntityHealth(ped, order.health)
        SetPedSuffersCriticalHits(ped, false)
    end
    local weapon = order.weapon and joaat(order.weapon)
    if weapon and not HasPedGotWeapon(ped, weapon, false) then GiveWeaponToPed(ped, weapon, 250, false, true) end
end

Orders.add('guard', function(ped, order)
    arm(ped, order)
    TaskGuardCurrentPosition(ped, 15.0, 15.0, true)
    return true
end)

Orders.add('hunt', function(ped, order)
    arm(ped, order)
    local here, nearest, best = GetEntityCoords(ped), nil, 1000.0
    for _, player in ipairs(GetActivePlayers()) do
        local other = GetPlayerPed(player)
        local away = #(GetEntityCoords(other) - here)
        if away < best and not IsEntityDead(other) then nearest, best = other, away end
    end
    if not nearest then return false end
    TaskCombatPed(ped, nearest, 0, 16)
    return true
end)

Orders.add('enter', function(ped, order)
    if not NetworkDoesNetworkIdExist(order.vehicle) then return false end
    deaf(ped)
    ClearPedTasks(ped)
    TaskEnterVehicle(ped, NetToVeh(order.vehicle), 12000, order.seat, 1.5, 1, 0)
    return true
end)

Orders.add('leave', function(ped)
    TaskLeaveAnyVehicle(ped, 0, 0)
    SetTimeout(3000, function()
        if DoesEntityExist(ped) then TaskWanderStandard(ped, 10.0, 10) end
    end)
    return true
end)

Orders.add('follow', function(ped, order)
    local player = GetPlayerFromServerId(order.who)
    local target = player ~= -1 and GetPlayerPed(player) or 0
    if target == 0 then return false end
    deaf(ped)
    ClearPedTasks(ped)
    TaskFollowToOffsetOfEntity(ped, target, 0.6, -1.2, 0.0, order.run and 3.0 or 1.5, -1, 2.0, true)
    return true
end)

Orders.add('stay', function(ped, order)
    deaf(ped)
    ClearPedTasks(ped)
    if order.anim then
        lib.requestAnimDict(order.anim.dict)
        TaskPlayAnim(ped, order.anim.dict, order.anim.clip, 4.0, 4.0, -1, 1, 0.0, false, false, false)
        RemoveAnimDict(order.anim.dict)
    else
        TaskStandStill(ped, -1)
    end
    return true
end)

CreateThread(function()
    AddRelationshipGroup('{{NAME}}_HOSTILE')
    SetRelationshipBetweenGroups(5, HOSTILE, PLAYERS)
    SetRelationshipBetweenGroups(5, PLAYERS, HOSTILE)

    local given = {} ---@type table<integer, integer> ped = number of the order it has from this player
    while true do
        for ped in pairs(given) do
            if not DoesEntityExist(ped) or not NetworkHasControlOfEntity(ped) then given[ped] = nil end
        end
        for _, ped in ipairs(GetGamePool('CPed')) do
            local order = NetworkGetEntityIsNetworked(ped) and Entity(ped).state['{{ident}}_order']
            if order and given[ped] ~= order.n and NetworkHasControlOfEntity(ped) and not IsEntityDead(ped) then
                local fn = kinds[order.kind]
                if not fn or fn(ped, order) then given[ped] = order.n end
            end
        end
        Wait(LOOK_MS)
    end
end)
