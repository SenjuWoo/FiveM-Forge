for index, bench in ipairs(Config.Crafting.benches) do
    World.action({
        coords = bench.coords, radius = bench.radius, label = locale('crafting_use', locale(bench.label)), icon = 'fa-solid fa-hammer',
        onSelect = function() TriggerServerEvent('{{name}}:bench', index) end,
    })
    if bench.blip then
        World.blip({ coords = bench.coords, sprite = bench.blip.sprite, colour = bench.blip.colour, scale = 0.8, label = (locale(bench.label):gsub('^%l', string.upper)) })
    end
end
