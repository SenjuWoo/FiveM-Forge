local FIRST = 40000
local rooms, last = {}, 0

local function bucketOf(person)
    if not rooms[person] then
        last = last + 1
        rooms[person] = FIRST + last
    end
    return rooms[person]
end

exports('enter', function(source, person)
    local before = GetPlayerRoutingBucket(source)
    SetPlayerRoutingBucket(source, bucketOf(person))
    return before
end)

RegisterCommand('saverooms', function()
    SaveResourceFile(GetCurrentResourceName(), 'data/rooms.json', json.encode(rooms), -1)
end, true)
