local GUARDS <const> = joaat('{{NAME}}_GUARDS')
local PLAYERS <const> = joaat('PLAYER')
local blip ---@type integer?
local active = false

---@param target { coords: vector3, sprite: integer, label: string }?
local function route(target)
    if blip then World.removeBlip(blip) end
    blip = target and World.blip({ coords = target.coords, sprite = target.sprite, colour = 5, scale = 1.0, label = target.label })
    if blip then SetBlipRoute(blip, true) end
end

RegisterNetEvent('{{name}}:step', function(step, site, seconds)
    local place = Config.Sites[site]
    active = true
    if step == 'travel' then
        route({ coords = place.coords, sprite = 477, label = place.label })
        lib.notify({ title = locale('title'), description = locale('go_to', place.label, seconds // 60), type = 'info', duration = 10000 })
    elseif step == 'take' then
        lib.notify({ title = locale('title'), description = locale('guarded'), type = 'warning', duration = 8000 })
    else
        route({ coords = Config.DropOff, sprite = 478, label = locale('drop_off') })
        lib.notify({ title = locale('title'), description = locale('bring_back', seconds // 60), type = 'info', duration = 8000 })
    end
end)

RegisterNetEvent('{{name}}:ended', function(result, amount)
    active = false
    route(nil)
    lib.notify({ title = locale('title'), description = locale('ended_' .. result, amount), type = result == 'done' and 'success' or 'error', duration = 8000 })
end)

local function talk()
    if active then
        local answer = lib.alertDialog({ header = locale('title'), content = locale('give_up'), centered = true, cancel = true })
        if answer == 'confirm' then TriggerServerEvent('{{name}}:cancel') end
        return
    end

    local started, message, value = lib.callback.await('{{name}}:start', false)
    if not started then lib.notify({ title = locale('title'), description = locale(message or 'refused', value), type = 'error' }) end
end

World.npc(Config.Contact)
World.action({
    coords = Config.Contact.coords.xyz,
    radius = Config.Distance,
    label = locale('talk'),
    icon = 'fa-solid fa-comments',
    onSelect = talk,
})

---@param ped integer
---@param guard { weapon: string, accuracy: integer }
local function prepareGuard(ped, guard)
    SetPedRelationshipGroupHash(ped, GUARDS)
    SetPedFleeAttributes(ped, 0, false)
    SetPedCombatAttributes(ped, 0, true) -- may use cover
    SetPedCombatAttributes(ped, 5, true) -- fights, whatever happens
    SetPedCombatAbility(ped, 1)
    SetPedCombatRange(ped, 1)
    SetPedCombatMovement(ped, 1)
    SetPedAccuracy(ped, guard.accuracy)
    if not HasPedGotWeapon(ped, joaat(guard.weapon), false) then GiveWeaponToPed(ped, joaat(guard.weapon), 250, false, true) end
    TaskGuardCurrentPosition(ped, 15.0, 15.0, true)
end

-- Behaviour is not synced: whoever controls a guard gives it its orders, also after control moved to another player.
CreateThread(function()
    AddRelationshipGroup('{{NAME}}_GUARDS')
    SetRelationshipBetweenGroups(5, GUARDS, PLAYERS)
    SetRelationshipBetweenGroups(5, PLAYERS, GUARDS)

    local prepared = {} ---@type table<integer, true>
    while true do
        for ped in pairs(prepared) do
            if not DoesEntityExist(ped) or not NetworkHasControlOfEntity(ped) then prepared[ped] = nil end
        end
        for _, ped in ipairs(GetGamePool('CPed')) do
            local guard = not prepared[ped] and NetworkGetEntityIsNetworked(ped) and Entity(ped).state['{{ident}}_guard']
            if guard and NetworkHasControlOfEntity(ped) and not IsEntityDead(ped) then
                prepareGuard(ped, guard)
                prepared[ped] = true
            end
        end
        Wait(1500)
    end
end)
