local function recorder()
    local rows = {}
    return function(x) rows[#rows + 1] = tostring(x) end, function() return table.concat(rows, ' ') end
end

case('thread: starts after the code that made it', function()
    local add, all = recorder()
    CreateThread(function() add 'a' end)
    CreateThread(function() add 'b' end)
    add 'main'
    Wait(100)
    return all()
end)

case('thread: CreateThreadNow runs at once until the first Wait', function()
    local add, all = recorder()
    Citizen.CreateThreadNow(function() add 'in' Wait(0) add 'later' end)
    add 'main'
    Wait(100)
    return all()
end)

case('thread: two loops take turns', function()
    local add, all = recorder()
    for _, name in ipairs({ 'a', 'b' }) do CreateThread(function() for i = 1, 3 do add(name .. i) Wait(0) end end) end
    Wait(600)
    return all()
end)

case('thread: one made inside another', function()
    local add, all = recorder()
    CreateThread(function()
        add 'outer'
        CreateThread(function() add 'inner' end)
        add 'outer goes on'
    end)
    CreateThread(function() add 'second' end)
    Wait(200)
    return all()
end)

case('thread: an error ends only that thread', function()
    local add, all = recorder()
    CreateThread(function() add 'a' error('expected: thread') end)
    CreateThread(function() add 'b' end)
    Wait(200)
    return all()
end)

case('timeout: order by time, then by age', function()
    local add, all = recorder()
    SetTimeout(200, function() add '200' end)
    SetTimeout(100, function() add '100 first' end)
    SetTimeout(0, function() add '0' end)
    SetTimeout(100, function() add '100 second' end)
    CreateThread(function() add 'thread' end)
    Wait(500)
    return all()
end)

case('timeout: several due in one tick', function()
    local add, all = recorder()
    for _, ms in ipairs({ 40, 10, 20 }) do SetTimeout(ms, function() add(ms) end) end
    Wait(300)
    return all()
end)

case('timeout: ClearTimeout', function()
    local hit = false
    local id = SetTimeout(100, function() hit = true end)
    ClearTimeout(id)
    Wait(300)
    return hit, math.type(id)
end)

case('timeout: ClearTimeout of something gone', function()
    local id = SetTimeout(0, function() end)
    Wait(200)
    return try(ClearTimeout, id), try(ClearTimeout, 99999999)
end)

case('timeout: a function that waits', function()
    local add, all = recorder()
    SetTimeout(0, function() add 'a' Wait(100) add 'b' end)
    Wait(500)
    return all()
end)

case('thread: what the calls return', function()
    return type(CreateThread(function() end)), type(SetTimeout(0, function() end)), type(Citizen.CreateThreadNow(function() end)), shown(Wait(0))
end)

-- A number as text puts the thread to sleep for good, in both engines.
for _, row in ipairs({ { 'nil' }, { 'negative', -5 }, { 'float', 0.5 }, { 'text', '0' }, { 'other text', 'x' }, { 'table', {} }, { 'boolean', true } }) do
    case('Wait: argument ' .. row[1], function()
        local state = 'never came back'
        CreateThread(function() Wait(row[2]) state = 'came back' end)
        Wait(200)
        return state
    end)
end

case('Wait: without an argument', function() Wait() return 'came back' end)

case('Wait: never shorter than asked', function()
    local from = GetGameTimer()
    Wait(120)
    return GetGameTimer() - from >= 119
end)

case('Wait: inside pcall', function() return pcall(function() Wait(0) return 'through' end) end)

case('Wait: inside pcall, then an error', function() return pcall(function() Wait(0) error('expected', 0) end) end)

case('Wait: inside a coroutine of the script', function()
    local co = coroutine.create(function(a) local b = coroutine.yield(a + 1) Wait(0) return b end)
    local first = table.pack(coroutine.resume(co, 1))
    local second = table.pack(coroutine.resume(co, 5))
    return first[2], second.n, second[2], coroutine.status(co)
end)

for _, row in ipairs({ { 'nothing', n = 0 }, { 'nil', n = 1 }, { 'zero', 0, n = 1 }, { 'a float', 0.5, n = 1 }, { 'a text', 'text', n = 1 }, { 'true', true, n = 1 } }) do
    case('coroutine: yielding ' .. row[1] .. ' by hand in a thread', function()
        local state = 'never came back'
        CreateThread(function() coroutine.yield(table.unpack(row, 2, row.n + 1)) state = 'came back' end)
        Wait(200)
        return state
    end)
end

case('coroutine: every script part is inside one', function()
    local _, main = coroutine.running()
    return main, coroutine.isyieldable()
end)

case('thread: not a function', function() return type(CreateThread(nil)), type(CreateThread('x')), type(CreateThread({})) end)
case('timeout: not a function', function() return type(SetTimeout(0, nil)), try(SetTimeout, 'x', function() end), try(SetTimeout, nil, function() end), try(SetTimeout) end)
case('timeout: odd times', function()
    local add, all = recorder()
    for _, ms in ipairs({ '5', -5, 1.5 }) do SetTimeout(ms, function() add(ms) end) end
    Wait(200)
    return all()
end)

case('thread: a callable table', function()
    local hit
    CreateThread(setmetatable({}, { __call = function() hit = true end }))
    local till = GetGameTimer() + 3000
    while not hit and GetGameTimer() < till do Wait(0) end      -- a busy PC has one frame in 100 ms, and then either of the two may come first
    return hit
end)

case('file: a wait at the top of a file lets the next file run', function() return TOP_LEVEL_ORDER end)
