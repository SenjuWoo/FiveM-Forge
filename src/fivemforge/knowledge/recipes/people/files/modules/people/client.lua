for _, person in ipairs(Config.People) do
    World.npc(person)
    World.action({
        coords = person.coords.xyz,
        radius = 2.0,
        label = locale('people_talk', person.name),
        icon = 'fa-solid fa-comments',
        onSelect = function() TriggerServerEvent('{{name}}:talk', person.id) end,
    })
    if person.blip then World.blip({ coords = person.coords.xyz, sprite = person.blip.sprite, colour = person.blip.colour, scale = 0.8, label = person.name }) end
end
