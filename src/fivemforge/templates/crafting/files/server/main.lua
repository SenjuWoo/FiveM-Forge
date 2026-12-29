---@class Work what a player is doing right now
---@field finishAt integer
---@field coords vector3
---@field finish fun(): boolean, string, integer?
---@field undo fun()? when the player gives up

local working = {} ---@type table<integer, Work>
local emptyUntil = {} ---@type table<string, integer> 'spot:place' -> game timer

---Starts timed work. Only one thing at a time per player; the items change hands in `finish`, never earlier.
---@param src integer
---@param seconds integer
---@param coords vector3
---@param finish fun(): boolean, string, integer?
---@param undo fun()?
---@return integer milliseconds
local function begin(src, seconds, coords, finish, undo)
    working[src] = { finishAt = GetGameTimer() + seconds * 1000, coords = coords, finish = finish, undo = undo }
    return seconds * 1000
end

---@param src integer
local function giveUp(src)
    local work = working[src]
    working[src] = nil
    if work and work.undo then work.undo() end
end

---@return integer|false milliseconds how long the client shows its progress bar
---@return string? message a key in locales/
lib.callback.register('{{name}}:gather', function(src, spotId, placeId)
    if not Guard.allow(src, 'begin', 1, 3) then return false, 'slow_down' end

    local spot = type(spotId) == 'string' and Config.Spots[spotId]
    local coords = spot and Guard.int(placeId, 1, #spot.places) and spot.places[placeId]
    if not coords or working[src] or not Framework.charId(src) then return false, 'refused' end
    if not Guard.near(src, coords, Config.Distance + 2.0) then return false, 'refused' end
    if spot.tool and Framework.itemCount(src, spot.tool) < 1 then return false, 'needs_tool' end

    local key = ('%s:%d'):format(spotId, math.tointeger(placeId))
    if (emptyUntil[key] or 0) > GetGameTimer() then return false, 'empty' end

    -- Taken at the start, so two players at the same place do not both get something.
    emptyUntil[key] = GetGameTimer() + (spot.seconds + spot.regrow) * 1000
    return begin(src, spot.seconds, coords, function()
        local amount = math.random(Config.Yield[spotId].min, Config.Yield[spotId].max)
        if not Framework.addItem(src, spot.item, amount) then
            emptyUntil[key] = nil
            return false, 'no_room'
        end
        return true, 'gathered', amount
    end, function() emptyUntil[key] = nil end)
end)

---@param src integer
---@param bench Bench
---@return boolean
local function mayUse(src, bench)
    if not bench.jobs then return true end

    local job = Framework.job(src)
    local grade = job and job.duty and bench.jobs[job.name]
    return grade ~= nil and grade ~= false and job.grade >= grade
end

---@return integer|false milliseconds how long the client shows its progress bar
---@return string? message a key in locales/
lib.callback.register('{{name}}:craft', function(src, benchId, recipeId, batch)
    if not Guard.allow(src, 'begin', 1, 3) then return false, 'slow_down' end

    local bench = type(benchId) == 'string' and Config.Benches[benchId]
    local recipe = bench and lib.table.contains(bench.recipes, recipeId) and Config.Recipes[recipeId]
    batch = Guard.int(batch, 1, Config.MaxBatch)
    if not recipe or not batch or working[src] or not Framework.charId(src) then return false, 'refused' end
    if not Guard.near(src, bench.coords, Config.Distance + 2.0) or not mayUse(src, bench) then return false, 'refused' end

    for _, need in ipairs(recipe.needs) do
        if Framework.itemCount(src, need.name) < need.count * batch then return false, 'missing' end
    end

    return begin(src, recipe.seconds * batch, bench.coords, function()
        local taken = {}
        local function giveBack()
            for _, need in ipairs(taken) do Framework.addItem(src, need.name, need.count * batch) end
        end

        for _, need in ipairs(recipe.needs) do
            if not Framework.removeItem(src, need.name, need.count * batch) then
                giveBack()
                return false, 'missing'
            end
            taken[#taken + 1] = need
        end
        if not Framework.addItem(src, recipe.gives.name, recipe.gives.count * batch) then
            giveBack()
            return false, 'no_room'
        end
        TriggerEvent('{{name}}:crafted', src, recipeId, recipe.gives.count * batch)
        return true, 'crafted', recipe.gives.count * batch
    end)
end)

---@return boolean done
---@return string? message a key in locales/
---@return integer? amount
lib.callback.register('{{name}}:finish', function(src)
    local work = working[src]
    if not work then return false end

    if GetGameTimer() < work.finishAt or not Guard.near(src, work.coords, Config.Distance + 2.0) then
        giveUp(src)
        return false, 'refused'
    end
    working[src] = nil
    return work.finish()
end)

RegisterNetEvent('{{name}}:cancel', function()
    giveUp(source)
end)

AddEventHandler('playerDropped', function()
    giveUp(source)
end)
