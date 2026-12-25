local people = {}

exports('GetCore', function() return { Config = Config } end)
exports('GetPlayer', function(source) return people[source] end)
exports('CallPerson', function(source, method, ...) return people[source][method](people[source], ...) end)

RegisterNetEvent('ember:load', function(id)
    local source = source
    people[source] = MySQL.single.await('SELECT * FROM ember_people WHERE id = ? AND license = ?', { id, GetPlayerIdentifierByType(source, 'license') })
    TriggerEvent('ember:loaded', source)
end)

AddEventHandler('playerDropped', function()
    local person = people[source]
    if not person then return end
    MySQL.update('UPDATE ember_people SET money = ?, seen = CURRENT_TIMESTAMP WHERE id = ?', { person.money, person.id })
end)
