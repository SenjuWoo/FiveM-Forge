--@if uses_npc=yes
-- Actions, people and blips at fixed places. Everything here exists on this client only and goes away with the resource.
--@else
-- Actions and blips at fixed places. Everything here exists on this client only and goes away with the resource.
--@end
World = {}

---@class Action
---@field coords vector3
---@field radius number
---@field label string
---@field icon string
---@field onSelect fun()
---@field can? fun(): boolean asked again and again while the player is near: false hides the action
--@if uses_driving=yes
---@field driving? boolean for people at the wheel, who cannot use ox_target: always a text and a key, and only in a vehicle
--@end

local LOOK_MS <const> = 200 -- how often the nearest action is looked for while the player is near one

local useTarget = GetResourceState('ox_target') == 'started'
local near = {} ---@type table<Action, true> what the player is in reach of, without ox_target
local current ---@type Action? the nearest of them that is possible now
local watching = false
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

---@param action Action
---@return boolean
local function possible(action)
--@if uses_driving=yes
    if (cache.seat == -1) ~= (action.driving == true) then return false end
--@end
    return not action.can or action.can() == true
end

---Places can overlap: the nearest one counts, and when the player leaves it the next one is offered.
local function pick()
    local here = GetEntityCoords(cache.ped)
    local best, distance ---@type Action?, number?
    for action in pairs(near) do
        local away = #(here - action.coords)
        if (not distance or away < distance) and possible(action) then best, distance = action, away end
    end
    if best == current then return end

    current = best
    if best then
        lib.showTextUI(('[%s] %s'):format(key:getCurrentKey(), best.label))
    else
        lib.hideTextUI()
    end
end

local function watch()
    if watching then return end
    watching = true
    CreateThread(function()
        while next(near) do
            pick()
            Wait(LOOK_MS)
        end
        watching = false
    end)
end

---Offers an action at a place: an ox_target option when ox_target runs, else a text and a key.
---@param action Action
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
            options = { {
                label = action.label,
                icon = action.icon,
                distance = action.radius + 1.0,
                canInteract = action.can,
                onSelect = action.onSelect,
            } },
        })
        return function() exports.ox_target:removeZone(zone) end
    end

    local function leave()
        near[action] = nil
        pick()
    end
    local point = lib.points.new({
        coords = action.coords,
        distance = action.radius,
        onEnter = function()
            near[action] = true
            pick()
            watch()
        end,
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
---@return fun() remove
function World.npc(npc)
    local gone = false
    local function clear(id)
        if peds[id] then DeleteEntity(peds[id]) end
        peds[id] = nil
    end
    local point = lib.points.new({
        coords = npc.coords.xyz,
        distance = 60.0,
        onEnter = function(self)
            local model = lib.requestModel(npc.model)
            if gone or peds[self.id] then return SetModelAsNoLongerNeeded(model) end

            local ped = CreatePed(4, model, npc.coords.x, npc.coords.y, npc.coords.z - 1.0, npc.coords.w, false, false)
            SetModelAsNoLongerNeeded(model)
            FreezeEntityPosition(ped, true)
            SetEntityInvincible(ped, true)
            SetBlockingOfNonTemporaryEvents(ped, true)
            if npc.scenario then TaskStartScenarioInPlace(ped, npc.scenario, 0, true) end
            peds[self.id] = ped
        end,
        onExit = function(self) clear(self.id) end,
    })
    return function()
        gone = true
        clear(point.id)
        point:remove()
    end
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
