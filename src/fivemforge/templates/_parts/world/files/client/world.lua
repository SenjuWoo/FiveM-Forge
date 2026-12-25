--@if uses_npc=yes
-- Actions, people and blips at fixed places. Everything here exists on this client only and goes away with the resource.
--@else
-- Actions and blips at fixed places. Everything here exists on this client only and goes away with the resource.
--@end
World = {}

local useTarget = GetResourceState('ox_target') == 'started'
local current ---@type { label: string, onSelect: fun() }? the action the player stands at, without ox_target
local blips = {}
--@if uses_npc=yes
local peds = {} ---@type table<integer, integer>
--@end

--@if uses_driving=yes
local key = lib.addKeybind({
--@else
local key = not useTarget and lib.addKeybind({
--@end
    name = '{{ident}}_action',
    description = locale('key_name'),
    defaultKey = 'E',
    onPressed = function()
        if current and not lib.progressActive() and not IsNuiFocused() then current.onSelect() end
    end,
})

---Offers an action at a place: an ox_target option when ox_target runs, else a text and a key.
--@if uses_driving=yes
---With `driving` it is for people at the wheel, who cannot use ox_target: always a text and a key, and only in a vehicle.
---@param action { coords: vector3, radius: number, label: string, icon: string, driving: boolean?, onSelect: fun() }
--@else
---@param action { coords: vector3, radius: number, label: string, icon: string, onSelect: fun() }
--@end
---@return fun() remove
function World.action(action)
--@if uses_driving=yes
    if useTarget and not action.driving then
--@else
    if useTarget then
--@end
        local zone = exports.ox_target:addSphereZone({
            coords = action.coords,
            radius = action.radius,
            options = { { label = action.label, icon = action.icon, distance = action.radius + 1.0, onSelect = action.onSelect } },
        })
        return function() exports.ox_target:removeZone(zone) end
    end

    local function leave()
        if current ~= action then return end
        current = nil
        lib.hideTextUI()
    end
    local point = lib.points.new({
        coords = action.coords,
        distance = action.radius,
--@if uses_driving=yes
        nearby = function()
            local possible = (cache.seat == -1) == (action.driving == true)
            if possible and not current then
                current = action
                lib.showTextUI(('[%s] %s'):format(key:getCurrentKey(), action.label))
            elseif not possible then
                leave()
            end
            Wait(200)
        end,
--@else
        onEnter = function()
            current = action
            lib.showTextUI(('[%s] %s'):format(key:getCurrentKey(), action.label))
        end,
--@end
        onExit = leave,
    })
    return function()
        leave()
        point:remove()
    end
end

---@param blip { coords: vector3, sprite: integer, colour: integer, scale: number, label: string }
---@return integer handle
function World.blip(blip)
    local handle = AddBlipForCoord(blip.coords.x, blip.coords.y, blip.coords.z)
    SetBlipSprite(handle, blip.sprite)
    SetBlipColour(handle, blip.colour)
    SetBlipScale(handle, blip.scale)
    SetBlipAsShortRange(handle, true)
    BeginTextCommandSetBlipName('STRING')
    AddTextComponentSubstringPlayerName(blip.label)
    EndTextCommandSetBlipName(handle)
    blips[handle] = true
    return handle
end

---@param handle integer
function World.removeBlip(handle)
    blips[handle] = nil
    RemoveBlip(handle)
end
--@if uses_npc=yes

---Lets a ped stand at a place while the player is near.
---@param npc { model: string, coords: vector4, scenario: string? }
function World.npc(npc)
    lib.points.new({
        coords = npc.coords.xyz,
        distance = 60.0,
        onEnter = function(self)
            local model = lib.requestModel(npc.model)
            local ped = CreatePed(4, model, npc.coords.x, npc.coords.y, npc.coords.z - 1.0, npc.coords.w, false, false)
            SetModelAsNoLongerNeeded(model)
            FreezeEntityPosition(ped, true)
            SetEntityInvincible(ped, true)
            SetBlockingOfNonTemporaryEvents(ped, true)
            if npc.scenario then TaskStartScenarioInPlace(ped, npc.scenario, 0, true) end
            peds[self.id] = ped
        end,
        onExit = function(self)
            if peds[self.id] then DeleteEntity(peds[self.id]) end
            peds[self.id] = nil
        end,
    })
end
--@end

AddEventHandler('onResourceStop', function(resource)
    if resource ~= cache.resource then return end

    if current then lib.hideTextUI() end
    for handle in pairs(blips) do RemoveBlip(handle) end
--@if uses_npc=yes
    for _, ped in pairs(peds) do DeleteEntity(ped) end
--@end
end)
