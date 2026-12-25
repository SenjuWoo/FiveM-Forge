local Players = {}
local function rank(src) local p = Players[src] return p and p.rank or 0 end
local function mayTouch(src) return rank(src) >= 3 end
local function answer(name, fn)
    lib.callback.register(name, function(src, ...)
        if not Players[src] then return end
        return fn(src, ...)
    end)
end
local Callbacks = {
    ['town:gift'] = function(src, n) exports.ox_inventory:AddItem(src, 'money', n) end,
    ['town:look'] = function(src) return Players[src].name end,
}
for name, fn in pairs(Callbacks) do answer(name, fn) end

local Actions = {
    kick = { need = 'mod', run = function(src, target, why) DropPlayer(target, why) end },
    pay = { need = 'boss', run = function(src, target, n) exports.ox_inventory:AddItem(target, 'money', n) end },
    wave = { run = function(src) TriggerClientEvent('town:wave', -1, src) end },
}
RegisterNetEvent('town:action', function(name, ...)
    local src = source
    local a = Actions[name]
    if not a then return end
    if a.need and not IsPlayerAceAllowed(src, 'town.' .. a.need) then return end
    a.run(src, ...)
end)

RegisterNetEvent('town:note', function(id, text)
    local src = source
    if not mayTouch(src) then DropPlayer(src, 'no') end
    SaveResourceFile(GetCurrentResourceName(), 'notes/' .. id, text, -1)
end)
RegisterNetEvent('town:note2', function(id, text)
    local src = source
    if not mayTouch(src) then print(src) return end
    SaveResourceFile(GetCurrentResourceName(), 'notes/' .. id, text, -1)
end)
RegisterCommand('townrestart', function(src, args)
    if src == 0 or mayTouch(src) then
        ExecuteCommand('ensure ' .. args[1])
    end
end, false)
RegisterCommand('townstop', function(src, args)
    if src == 0 or mayTouch(src) then print(args[1]) end
    ExecuteCommand('stop ' .. args[1])
end, false)
RegisterNetEvent('town:fine', function(target, n)
    local src = source
    if rank(target) >= 3 then return end
    local p = exports.qbx_core:GetPlayer(target)
    p.Functions.RemoveMoney('bank', 100)
end)
RegisterNetEvent('town:del', function(net)
    local src = source
    local ent = NetworkGetEntityFromNetworkId(net)
    if #(GetEntityCoords(ent) - GetEntityCoords(GetPlayerPed(src))) > 5.0 then return end
    DeleteEntity(ent)
end)
AddEventHandler('playerJoining', function() Players[source] = { name = GetPlayerName(source), rank = 0 } end)
AddEventHandler('playerDropped', function() Players[source] = nil end)
