---@param done boolean|integer|nil
---@param message string? a key in locales/
---@param amount integer?
---@param label string
local function show(label, done, message, amount)
    if message then lib.notify({ title = label, description = locale(message, amount), type = done and 'success' or 'error' }) end
end

---Shows the progress bar for the time the server measured, then asks for the result.
---@param label string
---@param milliseconds integer|false
---@param message string?
local function work(label, milliseconds, message)
    if not milliseconds then return show(label, false, message) end

    local finished = lib.progressBar({
        label = label,
        duration = milliseconds + 200, -- the server started counting a moment earlier; never finish before it
        canCancel = true,
        disable = { move = true, car = true, combat = true },
        anim = { scenario = 'PROP_HUMAN_BUM_BIN' },
    })
    if not finished then return TriggerServerEvent('{{name}}:cancel') end
    show(label, lib.callback.await('{{name}}:finish', false))
end

---@param benchId string
---@param recipeId string
local function craft(benchId, recipeId)
    local recipe = Config.Recipes[recipeId]
    local input = lib.inputDialog(recipe.label, {
        { type = 'slider', label = locale('amount'), min = 1, max = Config.MaxBatch, default = 1 },
    })
    if input then work(recipe.label, lib.callback.await('{{name}}:craft', false, benchId, recipeId, input[1])) end
end

for spotId, spot in pairs(Config.Spots) do
    for placeId, coords in ipairs(spot.places) do
        World.action({
            coords = coords,
            radius = Config.Distance,
            label = locale('gather', spot.label),
            icon = 'fa-solid fa-hand',
            onSelect = function() work(spot.label, lib.callback.await('{{name}}:gather', false, spotId, placeId)) end,
        })
    end
    if spot.blip then
        World.blip({ coords = spot.places[1], sprite = spot.blip.sprite, colour = spot.blip.colour, scale = spot.blip.scale, label = spot.label })
    end
end

for benchId, bench in pairs(Config.Benches) do
    local options = {}
    for _, recipeId in ipairs(bench.recipes) do
        local recipe, needs = Config.Recipes[recipeId], {}
        for i, need in ipairs(recipe.needs) do needs[i] = ('%dx %s'):format(need.count, need.label) end
        options[#options + 1] = {
            title = recipe.label,
            description = table.concat(needs, ', '),
            icon = 'hammer',
            onSelect = function() craft(benchId, recipeId) end,
        }
    end
    lib.registerContext({ id = '{{ident}}_' .. benchId, title = bench.label, options = options })

    World.action({
        coords = bench.coords,
        radius = Config.Distance,
        label = locale('use', bench.label),
        icon = 'fa-solid fa-hammer',
        onSelect = function() lib.showContext('{{ident}}_' .. benchId) end,
    })
    if bench.blip then
        World.blip({ coords = bench.coords, sprite = bench.blip.sprite, colour = bench.blip.colour, scale = bench.blip.scale, label = bench.label })
    end
end
