-- Which names a server script finds, and of which type. Read when the file loads, before a case looked up a native.
local found = {}
local function read(prefix, t)
    for k, v in next, t do
        -- natives, the scheduler's own variables, and what the harness and the cases define are not part of the question
        local own = prefix == '' and (({ case = 1, show = 1, shown = 1, try = 1, TOP_LEVEL_ORDER = 1 })[k] or k:find('^[A-Z]') and type(v) == 'function')
        if type(k) == 'string' and not k:find('^__cfx_internal') and not own then found[#found + 1] = { prefix .. k, type(v) } end
    end
end
read('', _G)
for _, name in ipairs({ 'Citizen', 'coroutine', 'debug', 'io', 'math', 'os', 'string', 'table', 'utf8', 'promise', 'json', 'msgpack' }) do read(name .. '.', _G[name]) end
table.sort(found, function(a, b) return a[1] < b[1] end)
for _, row in ipairs(found) do case('name: ' .. row[1], function() return row[2] end) end

for _, name in ipairs({ 'Entity', 'Player', 'LocalPlayer', 'Wait', 'CreateThread', 'SetTimeout', 'ClearTimeout', 'RegisterNetEvent', 'RegisterServerEvent', 'AddEventHandler', 'RemoveEventHandler', 'TriggerEvent', 'TriggerClientEvent',
    'TriggerLatentClientEvent', 'TriggerServerEvent', 'TriggerLatentServerEvent', 'PerformHttpRequest', 'PerformHttpRequestAwait', 'RegisterNUICallback', 'SendNUIMessage', 'GetPlayers', 'GetPlayerIdentifiers', 'GetPlayerTokens', 'AddStateBagChangeHandler',
    'RegisterKeyMapping', 'RconPrint', 'RconLog', 'NetworkGetEntityFromNetworkId', 'glm', 'AddDirectEventHandler' }) do
    case('function: ' .. name, function() return type(_G[name]) end)
end
case('require: names it knows', function()
    local rows = {}
    for _, name in ipairs({ '_G', 'cfx', 'citizen', 'coroutine', 'debug', 'glm', 'io', 'json', 'lfs', 'lmprof', 'math', 'msgpack', 'os', 'package', 'promise', 'rapidjson', 'string', 'table', 'utf8' }) do
        local ok, lib = pcall(require, name)
        rows[#rows + 1] = name .. ' ' .. (ok and (lib == rawget(_G, name) and 'the global' or type(lib)) or 'no')
    end
    return table.concat(rows, ', ')
end)
