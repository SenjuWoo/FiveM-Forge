--[[
    The client says only which rock and which action. Whether the player is there, on duty and allowed is decided here,
    and the price comes from the config on the server.
]]
Core.registerGroup(Config.Group, {
    label = 'Quarry',
    type = 'job',
    grades = { { label = 'Digger' }, { label = 'Foreman', permissions = { 'invite' } } },
})

local workers = {} ---@type table<integer, { stones: integer, rested: table<integer, integer>, rock: integer?, started: integer? }>

Core.onLoaded(function(src) workers[src] = workers[src] or { stones = 0, rested = {} } end)
Core.onUnloaded(function(src) workers[src] = nil end)

local function near(src, coords)
    return #(GetEntityCoords(GetPlayerPed(src)) - coords) <= Config.Radius + 1.0
end

---The work of a player who stands at `coords`, and the group of the player.
local function workerAt(src, coords)
    local worker = workers[src]
    if not worker or not near(src, coords) then return nil, 'too_far' end
    return worker, Core.getGroup(src, Config.Group)
end

lib.callback.register('{{name}}_miner:duty', function(src)
    local worker, group = workerAt(src, Config.Office)
    if not worker then return false, group end
    if not group then return Core.setGroup(src, Config.Group, 1) and Core.setDuty(src, Config.Group, true) end
    return Core.setDuty(src, Config.Group, not group.active)
end)

lib.callback.register('{{name}}_miner:start', function(src, index)
    local rock = math.type(index) == 'integer' and Config.Rocks[index]
    if not rock then return false, 'too_far' end

    local worker, group = workerAt(src, rock)
    if not worker then return false, group end
    if not group or not group.active then return false, 'not_on_duty' end
    if worker.stones >= Config.Load then return false, 'full' end
    if (worker.rested[index] or 0) > os.time() then return false, 'resting' end

    worker.rock, worker.started = index, GetGameTimer()
    return true
end)

lib.callback.register('{{name}}_miner:finish', function(src)
    local worker = workers[src]
    local index = worker and worker.rock
    if not index then return false, 'failed' end

    worker.rock = nil -- one start, one finish
    if not near(src, Config.Rocks[index]) then return false, 'too_far' end
    if GetGameTimer() - worker.started < Config.MineSeconds * 1000 - 500 then return false, 'too_fast' end

    worker.stones = worker.stones + 1
    worker.rested[index] = os.time() + Config.RestSeconds
    return worker.stones
end)

lib.callback.register('{{name}}_miner:sell', function(src)
    local worker, group = workerAt(src, Config.Office)
    if not worker then return false, group end
    if not group or not group.active then return false, 'not_on_duty' end

    local stones = worker.stones
    if stones == 0 then return false, 'nothing' end

    worker.stones = 0 -- taken before the payment: a second click finds nothing to sell
    local pay = stones * Config.Pay[group.grade]
    if not Core.addMoney(src, 'cash', pay, 'sold stones') then
        worker.stones = stones
        return false, 'failed'
    end
    return stones, pay
end)
