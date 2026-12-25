case('promise: the table', function()
    local names = {}
    for k, v in pairs(promise) do names[#names + 1] = k .. ' ' .. type(v) end
    table.sort(names)
    return names, promise.new()
end)

case('promise: resolved before the Await', function()
    local p = promise.new()
    p:resolve('early')
    return Citizen.Await(p), p.state
end)

case('promise: resolved later', function()
    local p = promise.new()
    SetTimeout(50, function() p:resolve('late') end)
    return Citizen.Await(p)
end)

case('promise: only the first value arrives', function()
    local p = promise.new()
    p:resolve('a', 'b')
    return Citizen.Await(p)
end)

case('promise: the second resolve does nothing', function()
    local p = promise.new()
    p:resolve(1)
    p:resolve(2)
    p:reject(3)
    return Citizen.Await(p)
end)

for name, value in pairs({ text = 'reason', table = { code = 7 }, number = 5 }) do
    case('promise: rejected with a ' .. name, function()
        local p = promise.new()
        SetTimeout(0, function() p:reject(value) end)
        return pcall(Citizen.Await, p)
    end)
    case('promise: rejected before the Await with a ' .. name, function()
        local p = promise.new()
        p:reject(value)
        return pcall(Citizen.Await, p)
    end)
end

case('promise: rejected with nil', function()
    local p = promise.new()
    p:reject(nil)
    return pcall(Citizen.Await, p)
end)

case('promise: the error names the line of the Await', function()
    local p = promise.new()
    p:reject('reason')
    return pcall(function() return (Citizen.Await(p)) end)
end)

case('promise: next changes the value', function()
    local p = promise.new()
    local q = p:next(function(v) return v * 2 end):next(function(v) return v + 1 end)
    p:resolve(20)
    return Citizen.Await(q)
end)

case('promise: next may return a promise', function()
    local p = promise.new()
    local q = p:next(function(v)
        local inner = promise.new()
        SetTimeout(0, function() inner:resolve(v .. ' inner') end)
        return inner
    end)
    p:resolve('outer')
    return Citizen.Await(q)
end)

case('promise: an error in next rejects', function()
    local p = promise.new()
    local q = p:next(function() error('expected', 0) end)
    p:resolve(1)
    return pcall(Citizen.Await, q)
end)

case('promise: a rejection handler turns it into a value', function()
    local p = promise.new()
    local q = p:next(nil, function(why) return 'saved from ' .. why end)
    p:reject('trouble')
    return Citizen.Await(q)
end)

case('promise: next runs at once on a resolved promise', function()
    local p, order = promise.new(), 'before'
    p:resolve(1)
    p:next(function() order = order .. ' handler' end)
    order = order .. ' after'
    Wait(50)
    return order
end)

case('promise: all keeps the order of the list', function()
    local a, b = promise.new(), promise.new()
    SetTimeout(100, function() a:resolve('a') end)
    SetTimeout(0, function() b:resolve('b') end)
    return Citizen.Await(promise.all({ a, b }))
end)

case('promise: all with one failure', function()
    local a, b = promise.new(), promise.new()
    a:resolve('a')
    b:reject('b')
    return pcall(Citizen.Await, promise.all({ a, b }))
end)

case('promise: all of nothing', function() return Citizen.Await(promise.all({})) end)

case('promise: first', function()
    local a, b = promise.new(), promise.new()
    SetTimeout(200, function() a:resolve('a') end)
    SetTimeout(0, function() b:resolve('b') end)
    return Citizen.Await(promise.first({ a, b }))
end)

case('promise: map', function()
    return Citizen.Await(promise.map({ 1, 2, 3 }, function(v)
        local p = promise.new()
        p:resolve(v * 10)
        return p
    end))
end)

case('promise: Await on something else', function()
    return try(Citizen.Await, 5), try(Citizen.Await, 'x')
end)

case('promise: two threads wait for one promise', function()
    local p, order = promise.new(), {}
    for i = 1, 2 do CreateThread(function() order[#order + 1] = i .. tostring(Citizen.Await(p)) end) end
    Wait(100)
    p:resolve('!')
    Wait(100)
    return order
end)
