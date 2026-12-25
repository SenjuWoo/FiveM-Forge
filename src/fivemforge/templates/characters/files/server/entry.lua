-- The way from the selection into the world. Until a place is chosen every player is alone in a routing bucket of their own.
-- Being there is the whole state: it survives a restart of this resource, and no client can claim it.
Entry = {}

local BUCKET <const> = 20000 -- plus the server id
local told = false
--@if framework!=standalone

-- The core saves the place of the ped when somebody leaves, also while that is still the stage of the selection.
local lastPlaces = {} ---@type table<integer, { id: string, at: vector4 }>
--@end

---@param src integer
---@return boolean waiting true from the selection until the player has a place
function Entry.isWaiting(src)
    return GetPlayerRoutingBucket(src) == BUCKET + src
end

---@param character table
---@return { Key: string, Label: string?, At: vector4 }[]
local function placesOf(character)
    local places = {}
    if Config.LastPlace and character.position then places[1] = { Key = 'last', At = character.position } end
    for _, place in ipairs(Config.Spawns) do
--@if framework=standalone
        places[#places + 1] = place
--@else
        if not place.Job or place.Job == character.job then places[#places + 1] = place end
--@end
    end
    return places
end

---A client asks this first, and again after every logout and every restart of this resource.
lib.callback.register('{{name}}:enter', function(src)
    local problem = Core.problem()
    if problem then
        if not told then print(('^1%s stays off: %s^7'):format(GetCurrentResourceName(), problem)) end
        told = true
        return 'off'
    end
--@if framework=standalone
    if not Core.isReady() then return false end
--@end
    if Core.character(src) and not Entry.isWaiting(src) then return 'playing' end

    SetRoutingBucketPopulationEnabled(BUCKET + src, false)
    SetRoutingBucketEntityLockdownMode(BUCKET + src, 'strict')
    Core.setBucket(src, BUCKET + src)
    return Core.character(src) and 'arriving' or 'choosing'
end)

lib.callback.register('{{name}}:arrive', function(src)
    local character = Entry.isWaiting(src) and Core.character(src)
    if not character then return false end

    local places = {}
    for i, place in ipairs(placesOf(character)) do places[i] = { key = place.Key, label = place.Label } end
--@if framework!=standalone
    if character.position then lastPlaces[src] = { id = character.id, at = character.position } end
--@end
    return { id = character.id, gender = character.gender, undressed = Core.isUndressed(character), places = places }
end)

---The client names a place, the server knows where it is.
lib.callback.register('{{name}}:spawn', function(src, key)
    local character = Entry.isWaiting(src) and Core.character(src)
    if not character then return false end

    for _, place in ipairs(placesOf(character)) do
        if place.Key == key then
            Core.setBucket(src, 0)
--@if framework=standalone
            Core.entered(src, place.At)
--@end
            return place.At
        end
    end
    return false
end)

lib.addCommand('relog', { help = Config.Relog.Help, restricted = Config.Relog.Group }, function(src)
    if src > 0 and Core.character(src) and not Entry.isWaiting(src) then Core.logout(src) end
end)
--@if framework!=standalone

AddEventHandler('playerDropped', function()
    local src = source
    local last = lastPlaces[src]
    lastPlaces[src] = nil
    if not last or #(GetEntityCoords(GetPlayerPed(src)) - Config.Scene.Ped.xyz) > 3.0 then return end

    SetTimeout(2000, function() -- after the core has saved
        MySQL.update('UPDATE players SET position = ? WHERE citizenid = ?', { json.encode(last.at), last.id })
    end)
end)
--@end

CreateThread(function()
--@if framework=standalone
    if not Config.Spawns[1] then error('config/server.lua: Config.Spawns needs a place') end
--@else
    for _, place in ipairs(Config.Spawns) do
        if not place.Job then return end
    end
    error('config/server.lua: Config.Spawns needs a place without a Job')
--@end
end)
