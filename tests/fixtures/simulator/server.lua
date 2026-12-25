Seen = {}
for _, name in ipairs({ 'serverEntityCreated', 'entityCreating', 'entityCreated' }) do
    AddEventHandler(name, function(entity) Seen[#Seen + 1] = { name, DoesEntityExist(entity) and true } end)
end

RegisterNetEvent('sim:add', function(n) Total = (Total or 0) + n end)
RegisterNetEvent('sim:crash', function() error('wanted crash') end)

AddEventHandler('playerConnecting', function(_, _, deferrals)
    local src = source
    if GetConvar('sim:gate', 'off') == 'off' then return end
    deferrals.defer()
    Wait(tonumber(GetConvar('sim:gate', '0')))
    if IsPlayerAceAllowed(src, 'sim.join') then deferrals.done() else deferrals.done('not on the list') end
end)
