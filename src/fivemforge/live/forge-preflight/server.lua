-- Test servers only. Gives the first player what the test needs: the console commands of the list, with {id} for the number of the player.
local MAX_SLOTS <const> = 10

local slots = GetConvarInt('sv_maxClients', 30)
if slots > MAX_SLOTS then
    print(('^1%s does nothing: sv_maxClients is %d, it only works up to %d.^7'):format(GetCurrentResourceName(), slots, MAX_SLOTS))
    return
end

local here = {} ---@type table<integer, boolean>
local most = 0

RegisterNetEvent('forge-preflight:ready', function()
    local player = source
    if here[player] then return end
    here[player] = true
    local count = 0
    for _ in pairs(here) do count = count + 1 end
    if count > most then
        most = count
        print(('PREFLIGHT|-|players|%d'):format(most))
    end
    for _, line in ipairs(Preflight.commands or {}) do
        ExecuteCommand((line:gsub('{id}', tostring(player))))
    end
    TriggerClientEvent('forge-preflight:go', player)
end)

RegisterNetEvent('forge-preflight:said', function(resource, id, word)
    if type(resource) ~= 'string' or type(id) ~= 'string' or type(word) ~= 'string' or #resource + #id + #word > 1000 then return end
    if id == 'done' then word = tostring(source) end -- one player who says it twice is no second player
    print(('PREFLIGHT|%s|%s|%s'):format(resource:gsub('[|%c]', ' '), id:gsub('[|%c]', ' '), (word:gsub('[|%c]', ' '))))
end)

AddEventHandler('playerDropped', function()
    here[source] = nil
end)
