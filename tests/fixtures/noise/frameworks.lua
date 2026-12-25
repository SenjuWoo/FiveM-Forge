-- One variable for two frameworks, and exports of libraries that are made in a loop. Read by tests/test_lint.py, format as in fixtures/lint.

--@ FW-MISSING bad server.lua
local core
local tag = GetResourceState('es_extended') == 'started' and 'esx' or 'qb'
if tag == 'esx' then
    core = exports.es_extended:getSharedObject()
elseif tag == 'qb' then
    core = exports['qb-core']:GetCoreObject()
end
local function find(src)
    if tag == 'qb' then return core.GetPlayerFromId(src) end --!
    if tag == 'esx' then return core.GetPlayerFromId(src) end
    return core.GetPlayerFromSomewhere(src) --!
end
RegisterCommand('find', function(src) print(find(src)) end, true)
--@ FW-MISSING good server.lua
local core
local tag = GetResourceState('es_extended') == 'started' and 'esx' or 'qb'
if tag == 'esx' then
    core = exports.es_extended:getSharedObject()
elseif tag == 'qb' then
    core = exports['qb-core']:GetCoreObject()
end
local function find(src)
    if tag == 'qb' then return core.Functions.GetPlayer(src) end
    if tag == 'esx' then return core.GetPlayerFromId(src) end
end
local function either(src) return core.GetPlayerFromId and core.GetPlayerFromId(src) or core.Functions.GetPlayer(src) end
local function item(name, use)
    if tag ~= 'esx' then return core.Functions.CreateUseableItem(name, use) end
    core.RegisterUsableItem(name, use)
end
RegisterCommand('find', function(src) print(find(src), either(src), item) end, true)

--@ FW-MISSING bad server.lua
RegisterCommand('rows', function()
    print(exports.oxmysql:query_later('SELECT 1')) --!
end, true)
--@ FW-MISSING good server.lua
RegisterCommand('rows', function()
    print(exports.oxmysql:query_async('SELECT 1'), exports['oxmysql']:scalarSync('SELECT 1'))
    exports.oxmysql:query('SELECT 1', {}, function(rows) print(#rows) end)
    exports.oxmysql:execute('SELECT 1')
end, true)
--@ FW-MISSING good client.lua
RegisterCommand('hello', function()
    exports.ox_lib:notify({ title = 'hello' })
    print(exports.ox_lib:progressActive())
end, false)
