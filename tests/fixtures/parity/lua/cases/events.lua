local serial = 0
local function fresh()
    serial = serial + 1
    return 'parity:event' .. serial
end

-- What one handler gets for these arguments.
local function through(...)
    local name, got = fresh(), 'not called'
    local h = AddEventHandler(name, function(...) got = shown(...) end)
    if not TriggerEvent(name, ...) then got = got .. ', cancelled' end
    RemoveEventHandler(h)
    return got
end

case('event: no argument', function() return through() end)
case('event: nil at the end', function() return through(1, nil), through(nil), through(nil, nil) end)
case('event: nil in the middle', function() return through(1, nil, 3), through(nil, 2) end)
case('event: numbers', function() return through(7, 7.0, -0.0, 2 ^ 40, 1 << 40) end)
case('event: tables', function() return through({ 1, 2 }, { a = 1 }, {}, { 1, nil, 3 }) end)
case('event: vectors', function() return through(vector3(1, 2, 3), { at = vector2(1, 2) }) end)
case('event: a function', function()
    local name, out = fresh(), nil
    AddEventHandler(name, function(fn) out = shown(type(fn), fn(4)) end)
    TriggerEvent(name, function(x) return x * 2 end)
    return out
end)
case('event: nobody listens', function() return TriggerEvent(fresh(), 1) and 'not cancelled' end)
case('event: the result is a number, not true', function() return math.type(TriggerEvent(fresh())), TriggerEvent(fresh()) == true end)

case('event: source inside a local event', function()
    local name, inside = fresh(), nil
    AddEventHandler(name, function() inside = shown(source, type(source)) end)
    TriggerEvent(name)
    return inside, source
end)

case('event: source after a Wait', function()
    local name, after = fresh(), nil
    AddEventHandler(name, function() Wait(50) after = shown(source) end)
    TriggerEvent(name)
    Wait(200)
    return after
end)

case('event: handlers run in the order they were added', function()
    local name, order = fresh(), {}
    for i = 1, 5 do AddEventHandler(name, function() order[#order + 1] = i end) end
    TriggerEvent(name)
    return order
end)

case('event: the same function twice', function()
    local name, n = fresh(), 0
    local function f() n = n + 1 end
    AddEventHandler(name, f)
    AddEventHandler(name, f)
    TriggerEvent(name)
    return n
end)

case('event: an error does not stop the others', function()
    local name, order = fresh(), {}
    AddEventHandler(name, function() order[#order + 1] = 'first' error('expected: event') end)
    AddEventHandler(name, function() order[#order + 1] = 'second' end)
    local ok = TriggerEvent(name)
    return order, ok and 'not cancelled'
end)

case('event: an error after a Wait', function()
    local name = fresh()
    AddEventHandler(name, function() Wait(0) error('expected: event after a wait') end)
    TriggerEvent(name)
    Wait(200)
    return 'goes on'
end)

case('event: a handler that waits does not hold the caller', function()
    local name, order = fresh(), {}
    AddEventHandler(name, function() order[#order + 1] = 'in' Wait(50) order[#order + 1] = 'later' end)
    TriggerEvent(name)
    order[#order + 1] = 'caller'
    Wait(300)
    return order
end)

case('event: cancelled', function()
    local name, seen = fresh(), {}
    AddEventHandler(name, function() seen[#seen + 1] = tostring(WasEventCanceled()) CancelEvent() seen[#seen + 1] = tostring(WasEventCanceled()) end)
    AddEventHandler(name, function() seen[#seen + 1] = tostring(WasEventCanceled()) end)
    local ok = TriggerEvent(name)
    return ok, WasEventCanceled(), seen
end)

case('event: not cancelled any more after the next one', function()
    local a, b = fresh(), fresh()
    AddEventHandler(a, function() CancelEvent() end)
    AddEventHandler(b, function() end)
    TriggerEvent(a)
    local first = WasEventCanceled()
    TriggerEvent(b)
    return first, WasEventCanceled()
end)

case('event: cancelling a nested one leaves the outer alone', function()
    local a, b = fresh(), fresh()
    AddEventHandler(b, function() CancelEvent() end)
    AddEventHandler(a, function() TriggerEvent(b) end)
    return TriggerEvent(a) and 'not cancelled', WasEventCanceled()
end)

case('event: removed', function()
    local name, n = fresh(), 0
    local h = AddEventHandler(name, function() n = n + 1 end)
    TriggerEvent(name)
    RemoveEventHandler(h)
    TriggerEvent(name)
    return n
end)

case('event: removing something wrong', function()
    local h = AddEventHandler(fresh(), function() end)
    RemoveEventHandler(h)
    return try(RemoveEventHandler, h), try(RemoveEventHandler, nil), try(RemoveEventHandler, 5), try(RemoveEventHandler, {})
end)

case('event: a handler removes itself', function()
    local name, order, h = fresh(), {}, nil
    h = AddEventHandler(name, function() order[#order + 1] = 'once' RemoveEventHandler(h) end)
    AddEventHandler(name, function() order[#order + 1] = 'other' end)
    TriggerEvent(name)
    TriggerEvent(name)
    return order
end)

case('event: a handler adds one', function()
    local name, order = fresh(), {}
    AddEventHandler(name, function()
        order[#order + 1] = 'a'
        if #order == 1 then AddEventHandler(name, function() order[#order + 1] = 'new' end) end
    end)
    TriggerEvent(name)
    local first = #order
    TriggerEvent(name)
    return first, order
end)

case('event: what AddEventHandler returns', function()
    local name = fresh()
    local h = AddEventHandler(name, function() end)
    local keys = {}
    for k, v in pairs(h) do keys[#keys + 1] = k .. ' ' .. type(v) end
    table.sort(keys)
    return keys, h.name == name
end)

case('event: RegisterNetEvent with and without a function', function()
    local name, n = fresh(), 0
    local out = type(RegisterNetEvent(name, function() n = n + 1 end))
    TriggerEvent(name)
    return n, out, shown(RegisterNetEvent(fresh())), type(RegisterServerEvent)
end)

case('event: wrong arguments', function()
    return try(AddEventHandler, 'x', nil), try(AddEventHandler, nil, function() end), try(TriggerEvent, nil), type(TriggerEvent({}))
end)

case('event: a table that holds itself', function()
    local t = {}
    t.me = t
    return TriggerEvent(fresh(), t) and 'sent'
end)

case('event: a thread cannot cross', function() return try(TriggerEvent, fresh(), coroutine.create(function() end)) end)

case('event: who called', function()
    local name, who = fresh(), 'not called'
    AddEventHandler(name, function() who = shown(GetInvokingResource()) end)
    TriggerEvent(name)
    return who
end)

case('event: TriggerServerEvent does not exist on the server', function() return type(TriggerServerEvent), try(function() TriggerServerEvent('x') end) end)

local started = {}
AddEventHandler('onResourceStart', function(name) started[#started + 1] = 'onResourceStart ' .. show(name) end)
AddEventHandler('onServerResourceStart', function(name) started[#started + 1] = 'onServerResourceStart ' .. show(name) end)
AddEventHandler('onResourceStarting', function(name) started[#started + 1] = 'onResourceStarting ' .. show(name) end)
case('event: a resource sees its own start', function() return started end)
