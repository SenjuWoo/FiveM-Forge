RegisterNetEvent('{{name}}:client:unloaded', client.onLogout)

RegisterNetEvent('{{name}}:client:groups', function(groups)
    local list = {}
    for name, group in pairs(groups) do list[name] = group.grade end
    client.setPlayerData('groups', list)
end)
