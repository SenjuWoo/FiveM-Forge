-- Places where a player presses a key. Each may have a marker and a blip; both go away with the place or the resource.
--   local place = Places.add({ coords = vector3(...), label = 'open the shop', onUse = function(place) ... end })
--   Places.remove(place)
Places = {}

local LOOK <const> = 500 -- ms between two searches for places close by
local COMMAND <const> = '{{ident}}_use'
local HELP <const> = ('~INPUT_%08X~ %%s'):format(joaat('+' .. COMMAND) & 0xFFFFFFFF) -- shows the key the player has set

---@class Place
---@field coords vector3
---@field label string what the key does, in the middle of a sentence: 'open the shop'
---@field onUse fun(place: Place)
---@field radius number? metres in which the key works (default 1.5)
---@field marker { type: integer, size: number, colour: integer[], sight: number }|false|nil false for none; the default is a small blue arrow
---@field blip { sprite: integer, colour: integer, label: string, scale: number? }?

local MARKER <const> = { type = 2, size = 0.3, colour = { 60, 130, 250, 180 }, sight = 15.0 }
local places = {} ---@type table<Place, { text: string, blip: integer? }>
local count = 0
local current ---@type Place?

---@param place Place
---@return Place
function Places.add(place)
    count = count + 1
    place.radius = place.radius or 1.5
    if place.marker == nil then place.marker = MARKER end

    local info = { text = ('{{NAME}}_PLACE_%d'):format(count) }
    AddTextEntry(info.text, HELP:format(place.label))
    if place.blip then
        info.blip = AddBlipForCoord(place.coords.x, place.coords.y, place.coords.z)
        SetBlipSprite(info.blip, place.blip.sprite)
        SetBlipColour(info.blip, place.blip.colour)
        SetBlipScale(info.blip, place.blip.scale or 0.8)
        SetBlipAsShortRange(info.blip, true)
        BeginTextCommandSetBlipName('STRING')
        AddTextComponentSubstringPlayerName(place.blip.label)
        EndTextCommandSetBlipName(info.blip)
    end
    places[place] = info
    return place
end

---@param place Place
function Places.remove(place)
    local info = places[place]
    if not info then return end
    if info.blip then RemoveBlip(info.blip) end
    if current == place then current = nil end
    places[place] = nil
end

---@param near Place[]
local function frame(near)
    local here = GetEntityCoords(PlayerPedId())
    local best, distance
    for _, place in ipairs(near) do
        local info, away = places[place], #(here - place.coords)
        if info and place.marker then
            local m, c = place.marker, place.coords
            DrawMarker(m.type, c.x, c.y, c.z, 0.0, 0.0, 0.0, 0.0, 180.0, 0.0, m.size, m.size, m.size,
                m.colour[1], m.colour[2], m.colour[3], m.colour[4] or 180, false, true, 2, false, nil, nil, false)
        end
        if info and away <= place.radius and (not distance or away < distance) then best, distance = place, away end
    end
    current = best
    if best then DisplayHelpTextThisFrame(places[best].text, false) end
end

CreateThread(function()
    while true do
        local here, near = GetEntityCoords(PlayerPedId()), {}
        for place in pairs(places) do
            local sight = place.marker and place.marker.sight or place.radius
            if #(here - place.coords) < sight + 10.0 then near[#near + 1] = place end
        end
        if #near == 0 then
            current = nil
            Wait(LOOK)
        else
            local stop = GetGameTimer() + LOOK
            repeat
                frame(near)
                Wait(0)
            until GetGameTimer() >= stop
        end
    end
end)

RegisterCommand('+' .. COMMAND, function()
    if current and not IsPauseMenuActive() and not IsNuiFocused() then current.onUse(current) end
end, false)
RegisterCommand('-' .. COMMAND, function() end, false)
RegisterKeyMapping('+' .. COMMAND, 'Use a marked place', 'keyboard', 'E')

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for _, info in pairs(places) do
        if info.blip then RemoveBlip(info.blip) end
    end
end)
