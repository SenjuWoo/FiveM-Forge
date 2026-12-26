-- Local, non-colliding props owned only by this dev client. No handle ever comes from a request.
local saved, active, history, busy = {}, nil, {}, false
local steps, turns, step = { 0.01, 0.1, 1.0 }, { 1, 5, 15 }, 2
local touched, message, untilTime = 0, '', 0
local LIMIT = 32

local function check(ok, why)
    if not ok then error(why, 0) end
end

local function vector(v, limit)
    check(type(v) == 'table' and #v == 3, 'expected a triple')
    for i = 1, 3 do
        check(type(v[i]) == 'number' and v[i] >= -limit and v[i] <= limit, 'invalid coordinate or rotation')
    end
    return { v[1] + 0.0, v[2] + 0.0, v[3] + 0.0 }
end

local function row(model, at, rot)
    check(type(model) == 'string' and #model <= 64 and model:match('^[%w_-]+$'), 'invalid prop name')
    return { model = model, at = vector(at, 50000), rot = vector(rot, 360) }
end

local function ours(item)
    local h = item.handle
    return DoesEntityExist(h) and not NetworkGetEntityIsNetworked(h)
        and (GetEntityModel(h) & 0xffffffff) == (joaat(item.data.model) & 0xffffffff)
end

local function discard(item)
    if item and ours(item) then DeleteEntity(item.handle) end
end

local function clear()
    if active and not active.index then discard(active) end
    for _, item in ipairs(saved) do discard(item) end
    saved, active, history = {}, nil, {}
end

local function apply(item, data)
    local h, p, r = item.handle, data.at, data.rot
    SetEntityCoordsNoOffset(h, p[1], p[2], p[3], false, false, true)
    SetEntityRotation(h, r[1], r[2], r[3], 2, true)
    item.data = data
end

local function cancel()
    if active and active.index then
        if ours(active) then
            apply(active, saved[active.index].data)
            ResetEntityAlpha(active.handle)
        end
    else
        discard(active)
    end
    active, history = nil, {}
end

local function spawn(data, start)
    local hash, p = joaat(data.model), data.at
    check(IsModelInCdimage(hash) and IsModelValid(hash) and not IsModelAPed(hash) and not IsModelAVehicle(hash),
        'expected a loaded game prop name: ' .. data.model)
    RequestModel(hash)
    while not HasModelLoaded(hash) do
        if ((GetGameTimer() - start) & 0xffffffff) > 10000 then
            SetModelAsNoLongerNeeded(hash)
            error('loading timed out: ' .. data.model, 0)
        end
        Wait(20)
    end
    local h = CreateObjectNoOffset(hash, p[1], p[2], p[3], false, false, false)
    SetModelAsNoLongerNeeded(hash)
    check(h ~= 0 and DoesEntityExist(h), 'could not create ' .. data.model)
    local item = { handle = h, data = data }
    local ok, why = pcall(function()
        FreezeEntityPosition(h, true)
        SetEntityCollision(h, false, false)
        apply(item, data)
    end)
    if not ok then discard(item); error(why, 0) end
    return item
end

local function change(nextData)
    history[#history + 1] = active.data
    if #history > 64 then table.remove(history, 1) end
    apply(active, nextData)
end

local function update(a, look)
    local mode, start = a.mode, GetGameTimer()
    check(type(mode) == 'string', 'expected placement operation')
    if mode == 'clear' then
        clear()
    elseif mode == 'remove' then
        check(not active or not active.index, 'confirm or cancel the edit first')
        check(#saved > 0, 'no confirmed prop to remove')
        discard(table.remove(saved))
    elseif mode == 'edit' then
        check(not active, 'confirm or cancel the current preview first')
        local item = type(a.index) == 'number' and saved[a.index]
        check(item and ours(item), 'choose a confirmed prop from the list')
        active = { handle = item.handle, data = item.data, index = a.index }
        SetEntityAlpha(active.handle, 204, false)
        message, history = '', {}
    elseif mode == 'start' then
        check(not active, 'confirm or cancel the current preview first')
        check(#saved < LIMIT, '32 props already placed, export and clear first')
        local at = a.at
        if not at then
            local hit = look()
            check(hit.hit, 'aim the camera at a surface or use --at X Y Z')
            at = { hit.pos.x, hit.pos.y, hit.pos.z }
        end
        active = spawn(row(a.model, at, a.rot or { 0, 0, 0 }), start)
        SetEntityAlpha(active.handle, 204, false)
        message, history = '', {}
    elseif mode == 'load' then
        check(not active and #saved == 0, 'export and clear this session before loading')
        check(type(a.items) == 'table' and #a.items > 0 and #a.items <= LIMIT, 'expected 1 to 32 props')
        local ok, why = pcall(function()
            for _, r in ipairs(a.items) do
                check(type(r) == 'table', 'invalid prop entry')
                saved[#saved + 1] = spawn(row(r.model, r.at, r.rot), start)
            end
        end)
        if not ok then clear(); error(why, 0) end
    elseif mode == 'cancel' then
        cancel()
    elseif mode ~= 'status' and mode ~= 'list' then
        check(active and ours(active), 'no active preview')
        local d = active.data
        if mode == 'set' then
            check(a.at or a.rot, 'set needs a transform')
            change(row(d.model, a.at or d.at, a.rot or d.rot))
        elseif mode == 'snap' then
            local h = active.handle
            if not PlaceObjectOnGroundProperly(h) then
                apply(active, d)
                error('ground unavailable here', 0)
            end
            local p, r = GetEntityCoords(h), GetEntityRotation(h, 2)
            local valid, snapped = pcall(row, d.model, { p.x, p.y, p.z }, { r.x, r.y, r.z })
            if not valid then
                apply(active, d)
                error(snapped, 0)
            end
            change(snapped)
        elseif mode == 'undo' then
            check(#history > 0, 'no earlier transform')
            apply(active, table.remove(history))
        elseif mode == 'confirm' then
            ResetEntityAlpha(active.handle)
            if active.index then
                saved[active.index].data = active.data
            else
                saved[#saved + 1] = active
            end
            active, history = nil, {}
        else
            error('unknown placement operation', 0)
        end
    end
    if mode ~= 'status' and mode ~= 'list' then touched = GetGameTimer() end
end

function Live.place(a, look)
    check(not busy, 'placement is still loading')
    busy = true
    local ok, why = pcall(update, a, look)
    busy = false
    if not ok then error(why, 0) end
    local items = {}
    for i, item in ipairs(saved) do items[i] = item.data end
    return { items = items, preview = active and active.data or nil, editing = active and active.index or nil }
end

local function line(y, text, red, green, blue)
    SetTextFont(0)
    SetTextScale(0.0, 0.33)
    SetTextColour(red, green, blue, 255)
    BeginTextCommandDisplayText('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandDisplayText(0.053, y)
end

local function draw()
    local d = active.data
    local p, r = d.at, d.rot
    DrawRect(0.235, 0.155, 0.39, 0.21, 9, 15, 24, 220)
    line(0.063, ('PLACE   %s    |    %d / 32 saved'):format(d.model:sub(1, 26), #saved), 103, 228, 216)
    line(0.094, ('XYZ     %.4f    %.4f    %.4f'):format(p[1], p[2], p[3]), 255, 255, 255)
    line(0.122, ('Pitch  %.2f      Roll  %.2f      Yaw  %.2f'):format(r[1], r[2], r[3]), 255, 255, 255)
    line(0.155, 'Arrows  XY      PgUp / PgDn  Z      Q / E  Yaw', 204, 217, 235)
    line(0.183, ('Tab  %.2f m / %d deg      G  Ground      Z  Undo'):format(steps[step], turns[step]), 204, 217, 235)
    line(0.215, GetGameTimer() < untilTime and message or 'Enter  Confirm      Backspace  Cancel', 255, 210, 130)
end

local keys = { 172, 173, 174, 175, 10, 11, 44, 38, 37, 47, 48, 191, 194, 51 }
local function input()
    for _, k in ipairs(keys) do DisableControlAction(0, k, true) end
    local function tap(k) return IsDisabledControlJustPressed(0, k) end
    local function delta(a, b) return (tap(a) and 1 or 0) - (tap(b) and 1 or 0) end
    if tap(194) then return update({ mode = 'cancel' }) end
    if tap(191) then return update({ mode = 'confirm' }) end
    if tap(48) then return update({ mode = 'undo' }) end
    if tap(47) then return update({ mode = 'snap' }) end
    if tap(37) then step, touched = step % #steps + 1, GetGameTimer() end
    local x, y, z, yaw = delta(175, 174), delta(172, 173), delta(10, 11), delta(44, 38)
    if x == 0 and y == 0 and z == 0 and yaw == 0 then return end
    local d, n = active.data, steps[step]
    local p, r = d.at, d.rot
    local heading = yaw == 0 and r[3] or (r[3] + yaw * turns[step]) % 360
    update({ mode = 'set', at = { p[1] + x * n, p[2] + y * n, p[3] + z * n }, rot = { r[1], r[2], heading } })
end

CreateThread(function()
    while true do
        if not busy then
            local elapsed = (GetGameTimer() - touched) & 0xffffffff
            if elapsed > 1800000 and #saved > 0 then clear()
            elseif active and (elapsed > 300000 or not ours(active)) then
                cancel()
            elseif active and not IsPauseMenuActive() and not IsNuiFocused() then
                draw()
                local ok, why = pcall(input)
                if not ok then message, untilTime = tostring(why), GetGameTimer() + 1800 end
            end
        end
        Wait(active and 0 or 250)
    end
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then clear() end
end)
