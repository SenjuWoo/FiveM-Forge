-- Things placed by hand, owned only by this dev client: props, peds and vehicles that collide with nothing, zones and spots that are only
-- drawn, and props of the map that are hidden. No handle ever comes from a request. Every confirmed change goes to the server half, which
-- keeps it in a file, so nothing is lost with the game.
local saved, active, history, future, busy = {}, nil, {}, {}, false
local steps, turns, step = { 0.01, 0.1, 1.0 }, { 1, 5, 15 }, 2
local touched, message, untilTime = 0, '', 0
local mode, fresh = 'move', true -- fresh: this session has not written yet, so an older file is somebody's work
local NEAR = 150.0
local HIDE_RADIUS = 0.5

local check, row = Live.check, Live.row
local SOLID = { prop = true, ped = true, vehicle = true }
local LEVEL = { ped = true, vehicle = false, zone = true, sphere = true, spot = true } -- stands upright: only yaw counts

-- ---- one thing ------------------------------------------------------------------------------------------------------------

local function ours(item)
    if not SOLID[item.data.kind] then return true end
    local h = item.handle
    return DoesEntityExist(h) and not NetworkGetEntityIsNetworked(h)
        and (GetEntityModel(h) & 0xffffffff) == (joaat(item.data.model) & 0xffffffff)
end

local function discard(item)
    if not item then return end
    local d = item.data
    if d.kind == 'hide' then
        RemoveModelHide(d.at[1], d.at[2], d.at[3], HIDE_RADIUS, joaat(d.model), false)
    elseif SOLID[d.kind] and ours(item) then
        DeleteEntity(item.handle)
    end
end

local function apply(item, data)
    if LEVEL[data.kind] then data.rot = { 0.0, 0.0, data.rot[3] } end
    if SOLID[data.kind] then
        local h, p, r = item.handle, data.at, data.rot
        if data.kind == 'prop' then
            SetEntityCoordsNoOffset(h, p[1], p[2], p[3], false, false, true)
        else -- the point on the ground, as CreatePed and CreateVehicle take it
            SetEntityCoords(h, p[1], p[2], p[3], false, false, false, false)
        end
        SetEntityRotation(h, r[1], r[2], r[3], 2, true)
    end
    item.data = data
end

local function modelOf(name, start)
    local hash = joaat(name)
    check(IsModelInCdimage(hash) and IsModelValid(hash), 'the game knows no model ' .. name .. '; is its resource started?')
    RequestModel(hash)
    while not HasModelLoaded(hash) do
        if ((GetGameTimer() - start) & 0xffffffff) > 10000 then
            SetModelAsNoLongerNeeded(hash)
            error('loading timed out: ' .. name, 0)
        end
        Wait(20)
    end
    return hash
end

local function kindOf(name)
    local hash = joaat(name)
    return IsModelAPed(hash) and 'ped' or IsModelAVehicle(hash) and 'vehicle' or 'prop'
end

local function spawn(data, start)
    local p = data.at
    if data.kind == 'hide' then
        CreateModelHide(p[1], p[2], p[3], HIDE_RADIUS, joaat(data.model), true)
        return { data = data }
    end
    if not SOLID[data.kind] then
        local item = {}
        apply(item, data)
        return item
    end
    check(kindOf(data.model) == data.kind, ('%s is a %s, not a %s'):format(data.model, kindOf(data.model), data.kind))
    local hash, h = modelOf(data.model, start), nil
    if data.kind == 'prop' then
        h = CreateObjectNoOffset(hash, p[1], p[2], p[3], false, false, false)
    elseif data.kind == 'ped' then
        h = CreatePed(4, hash, p[1], p[2], p[3], data.rot[3], false, false)
    else
        h = CreateVehicle(hash, p[1], p[2], p[3], data.rot[3], false, false)
    end
    SetModelAsNoLongerNeeded(hash)
    check(h ~= 0 and DoesEntityExist(h), 'could not create ' .. data.model)
    local item = { handle = h, data = data }
    local ok, why = pcall(function()
        FreezeEntityPosition(h, true)
        SetEntityCollision(h, false, false)
        if data.kind == 'ped' then
            SetPedDefaultComponentVariation(h)
            SetEntityInvincible(h, true)
            SetBlockingOfNonTemporaryEvents(h, true)
        end
        apply(item, data)
    end)
    if not ok then discard(item); error(why, 0) end
    return item
end

local function faint(item, on)
    if not SOLID[item.data.kind] then return end
    if on then SetEntityAlpha(item.handle, 204, false) else ResetEntityAlpha(item.handle) end
end

-- ---- the list ---------------------------------------------------------------------------------------------------------------

local function rows()
    local out = {}
    for i, item in ipairs(saved) do out[i] = item.data end
    return out
end

local function keep()
    local list = rows()
    if #json.encode(list) > 32768 then
        TriggerLatentServerEvent('forge-live:placed', 120000, list, fresh)
    else
        TriggerServerEvent('forge-live:placed', list, fresh)
    end
    fresh = false
end

local function clear()
    if active and not active.index then discard(active) end
    for _, item in ipairs(saved) do discard(item) end
    saved, active, history, future = {}, nil, {}, {}
    Live.gizmo.close()
end

local function cancel()
    if active and active.index then
        if ours(active) then
            apply(active, saved[active.index].data)
            faint(active, false)
        end
    else
        discard(active)
    end
    active, history, future = nil, {}, {}
    Live.gizmo.close()
end

local function change(nextData)
    history[#history + 1] = active.data
    if #history > 64 then table.remove(history, 1) end
    future = {}
    apply(active, nextData)
end

local function with(d, changes)
    return row({ kind = d.kind, model = d.model, name = d.name, at = changes.at or d.at, rot = changes.rot or d.rot, size = changes.size or d.size })
end

local function begin(item, index)
    active = { handle = item.handle, data = item.data, index = index }
    faint(active, true)
    message, history, future, mode = '', {}, {}, 'move'
end

local function aimed(look)
    local hit = look()
    check(hit.hit, 'aim the camera at a surface or use --at X Y Z')
    return { hit.pos.x, hit.pos.y, hit.pos.z }
end

-- ---- operations: the same words from the command line, from /forge and from a key --------------------------------------------

local ops = {}

function ops.clear()
    clear()
    keep()
end

function ops.remove(a)
    check(not active or not active.index, 'confirm or cancel the edit first')
    check(#saved > 0, 'nothing is placed yet')
    check(not a.index or saved[a.index], 'choose a number from the list')
    discard(table.remove(saved, a.index or #saved))
    keep()
end

function ops.edit(a)
    check(not active, 'confirm or cancel the current preview first')
    local item = type(a.index) == 'number' and saved[a.index]
    check(item and ours(item), 'choose a confirmed prop from the list')
    check(item.data.kind ~= 'hide', 'a hidden prop has nothing to move; remove brings it back')
    begin(item, a.index)
end

function ops.start(a, look, start)
    check(not active, 'confirm or cancel the current preview first')
    check(#saved < Live.LIMIT, Live.LIMIT .. ' things are placed already: save them with list --out, then clear')
    local kind = a.kind or kindOf(tostring(a.model))
    local item = spawn(row({ kind = kind, model = a.model, name = a.name, at = a.at or aimed(look), rot = a.rot or { 0, 0, 0 }, size = a.size }), start)
    begin(item)
end

function ops.hide(a, look, start)
    check(not active, 'confirm or cancel the current preview first')
    check(#saved < Live.LIMIT, Live.LIMIT .. ' things are placed already')
    local name, at = a.model, a.at
    if not name then
        local hit = look()
        check(hit.entity and hit.entity.name and hit.entity.kind == 'object' and not hit.entity.net, 'aim at a prop of the map')
        name, at = hit.entity.name, { hit.entity.pos.x, hit.entity.pos.y, hit.entity.pos.z }
    end
    saved[#saved + 1] = spawn(row({ kind = 'hide', model = name, at = at, rot = { 0, 0, 0 } }), start)
    keep()
end

function ops.load(a, _, start)
    check(not active and (a.more or #saved == 0), 'export and clear this session before loading')
    check(type(a.items) == 'table' and #a.items > 0 and #saved + #a.items <= Live.LIMIT, ('expected 1 to %d things'):format(Live.LIMIT))
    local ok, why = pcall(function()
        for _, r in ipairs(a.items) do saved[#saved + 1] = spawn(row(r), start) end
    end)
    if not ok then clear(); error(why, 0) end
    if not a.last then return end
    if a.again then fresh = false end -- these are the rows of the file itself, so there is nothing older to put aside
    keep()
end

function ops.cancel() cancel() end

local moving = {}

function moving.set(a)
    check(a.at or a.rot or a.size, 'set needs a transform')
    change(with(active.data, a))
end

function moving.snap()
    local d, h = active.data, active.handle
    if d.kind ~= 'prop' then
        local p = d.at
        local found, z = GetGroundZFor_3dCoord(p[1], p[2], p[3] + 1.0, false)
        check(found and found ~= 0, 'ground unavailable here')
        local half = d.kind == 'zone' and d.size[3] / 2 or 0.0
        return change(with(d, { at = { p[1], p[2], z + half } }))
    end
    if not PlaceObjectOnGroundProperly(h) then
        apply(active, d)
        error('ground unavailable here', 0)
    end
    local p, r = GetEntityCoords(h), GetEntityRotation(h, 2)
    local valid, snapped = pcall(with, d, { at = { p.x, p.y, p.z }, rot = { r.x, r.y, r.z } })
    if not valid then
        apply(active, d)
        error(snapped, 0)
    end
    change(snapped)
end

function moving.undo()
    check(#history > 0, 'no earlier transform')
    future[#future + 1] = active.data
    apply(active, table.remove(history))
end

function moving.redo()
    check(#future > 0, 'nothing was undone')
    history[#history + 1] = active.data
    apply(active, table.remove(future))
end

function moving.confirm()
    faint(active, false)
    if active.index then
        saved[active.index].data = active.data
    else
        saved[#saved + 1] = active
    end
    active, history, future = nil, {}, {}
    Live.gizmo.close()
    keep()
end

local function update(a, look)
    check(type(a.mode) == 'string', 'expected placement operation')
    if a.mode == 'status' or a.mode == 'list' then return end
    if ops[a.mode] then
        ops[a.mode](a, look, GetGameTimer())
    else
        check(active and ours(active), 'no active preview')
        check(moving[a.mode], 'unknown placement operation')
        moving[a.mode](a)
    end
    touched = GetGameTimer()
end

function Live.place(a, look)
    check(not busy, 'placement is still loading')
    busy = true
    local ok, why = pcall(update, a, look)
    busy = false
    if not ok then error(why, 0) end
    return { items = rows(), preview = active and active.data or nil, editing = active and active.index or nil }
end

-- ---- on the screen -------------------------------------------------------------------------------------------------------------

local function shape(d, edited)
    local p, s = d.at, d.size
    local r, g, b = 103, 228, 216
    if edited then r, g, b = 255, 190, 90 end
    if d.kind == 'zone' then
        Live.box(p, d.rot, { -s[1] / 2, -s[2] / 2, -s[3] / 2 }, { s[1] / 2, s[2] / 2, s[3] / 2 }, r, g, b, true)
    elseif d.kind == 'sphere' then
        DrawMarker(28, p[1], p[2], p[3], 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, s[1], s[1], s[1], r, g, b, 60, false, false, 2, false, nil, nil, false)
    elseif d.kind == 'spot' then
        local _, forward = Live.axes(d.rot)
        DrawMarker(1, p[1], p[2], p[3], 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.8, 0.8, 0.15, r, g, b, 150, false, false, 2, false, nil, nil, false)
        DrawLine(p[1], p[2], p[3] + 0.1, p[1] + forward[1] * 1.2, p[2] + forward[2] * 1.2, p[3] + 0.1, r, g, b, 255)
    end
end

local function shapes()
    local me, any = GetEntityCoords(PlayerPedId()), false
    for i, item in ipairs(saved) do
        local d = item.data
        if not SOLID[d.kind] and d.kind ~= 'hide' and not (active and active.index == i) then
            local x, y = d.at[1] - me.x, d.at[2] - me.y
            if x * x + y * y < NEAR * NEAR then
                shape(d, false)
                any = true
            end
        end
    end
    if active then shape(active.data, true) end
    return any
end

local function draw()
    local d = active.data
    local p, r, s = d.at, d.rot, d.size
    DrawRect(0.235, 0.168, 0.39, 0.236, 9, 15, 24, 220)
    Live.line(0.063, ('%s   %s    |    %d / %d saved'):format(d.kind:upper(), (d.model or d.name or ''):sub(1, 26), #saved, Live.LIMIT), 103, 228, 216)
    Live.line(0.094, ('XYZ     %.4f    %.4f    %.4f'):format(p[1], p[2], p[3]))
    Live.line(0.122, s and ('Size  %.2f   %.2f   %.2f      Yaw  %.2f'):format(s[1], s[2] or s[1], s[3] or s[1], r[3])
        or ('Pitch  %.2f      Roll  %.2f      Yaw  %.2f'):format(r[1], r[2], r[3]))
    Live.line(0.155, ('F  Mouse %s      R  %s      Tab  %.2f m / %d deg'):format(Live.gizmo.on and 'on' or 'off', mode:upper(), steps[step], turns[step]), 204, 217, 235)
    Live.line(0.183, 'Arrows, PgUp / PgDn  by hand      Q / E  Yaw', 204, 217, 235)
    Live.line(0.211, 'G  Ground      Z  Undo      Y  Redo      C  Copy', 204, 217, 235)
    Live.line(0.243, GetGameTimer() < untilTime and message or 'Enter  Confirm      Backspace  Cancel', 255, 210, 130)
end

local function say(text)
    message, untilTime = text, GetGameTimer() + 1800
end

-- ---- keys -----------------------------------------------------------------------------------------------------------------------

local KEY = { up = 172, down = 173, left = 174, right = 175, raise = 10, lower = 11, turnLeft = 44, turnRight = 38, step = 37, ground = 47, undo = 20, undoToo = 48,
    redo = 246, confirm = 191, cancel = 194, talk = 51, mouse = 23, mode = 45, copy = 26, look = 0, cover = 140 }
local pressed = {}

local function tap(k) return IsDisabledControlJustPressed(0, k) end

-- A tap is one step; a key that is held goes on after a moment.
local function held(k)
    local now = GetGameTimer()
    if tap(k) then
        pressed[k] = now + 350
        return 1
    end
    if pressed[k] and IsDisabledControlPressed(0, k) then
        if now < pressed[k] then return 0 end
        pressed[k] = now + 50
        return 1
    end
    pressed[k] = nil
    return 0
end

-- "Up" goes away from the camera along the nearest axis of the world, so that the arrows do what they look like.
local function ground(x, y)
    local quarter = math.floor(GetGameplayCamRot(2).z / 90 + 0.5) % 4
    for _ = 1, quarter do x, y = -y, x end
    return x, y
end

local function byHand()
    local x, y, z = held(KEY.right) - held(KEY.left), held(KEY.up) - held(KEY.down), held(KEY.raise) - held(KEY.lower)
    local yaw = held(KEY.turnLeft) - held(KEY.turnRight)
    if x == 0 and y == 0 and z == 0 and yaw == 0 then return end
    local d, n, angle = active.data, steps[step], turns[step]
    local p, r, s = d.at, { d.rot[1], d.rot[2], d.rot[3] }, d.size
    if mode == 'turn' then
        r[1], r[2], yaw = r[1] + y * angle, r[2] + z * angle, yaw - x
    elseif mode == 'size' and s then
        s = d.kind == 'sphere' and { s[1] + (x + y + z) * n } or { s[1] + x * n, s[2] + y * n, s[3] + z * n }
        x, y, z = 0, 0, 0
    end
    if mode ~= 'move' then x, y, z = 0, 0, 0 end
    x, y = ground(x, y)
    for i = 1, 2 do r[i] = (r[i] + 180) % 360 - 180 end
    if yaw ~= 0 then r[3] = (r[3] + yaw * angle) % 360 end
    update({ mode = 'set', at = { p[1] + x * n, p[2] + y * n, p[3] + z * n }, rot = r, size = s })
end

local dragged = -1000

local function byMouse()
    if not Live.gizmo.on or mode == 'size' then return end
    local at, rot = Live.gizmo.frame(active.data.at, active.data.rot)
    if not at then return end
    local nextData, now = with(active.data, { at = at, rot = rot }), GetGameTimer()
    if now - dragged > 250 then change(nextData) else apply(active, nextData) end -- one pull is one step back
    dragged, touched = now, now
end

local function input()
    for _, k in pairs(KEY) do if k ~= 0 then DisableControlAction(0, k, true) end end
    if tap(KEY.cancel) then return update({ mode = 'cancel' }) end
    if tap(KEY.confirm) then return update({ mode = 'confirm' }) end
    if tap(KEY.undo) or tap(KEY.undoToo) then return update({ mode = 'undo' }) end
    if tap(KEY.redo) then return update({ mode = 'redo' }) end
    if tap(KEY.ground) then return update({ mode = 'snap' }) end
    if tap(KEY.step) then step, touched = step % #steps + 1, GetGameTimer() end
    if tap(KEY.copy) then
        Live.copy(Live.lua(active.data))
        say('copied')
    end
    if tap(KEY.mode) then
        mode = mode == 'move' and 'turn' or mode == 'turn' and active.data.size and 'size' or 'move'
        if Live.gizmo.on then Live.gizmo.mode(mode) end
    end
    if tap(KEY.mouse) then
        if Live.gizmo.on then
            Live.gizmo.close()
        elseif Live.gizmo.open() then
            Live.gizmo.mode(mode)
        else
            say('this game has no gizmo: use the keys')
        end
    end
    byHand()
    if active then byMouse() end
end

CreateThread(function()
    local near = false
    while true do
        if not busy then
            local elapsed = (GetGameTimer() - touched) & 0xffffffff
            if active and (elapsed > 300000 or not ours(active)) then
                cancel()
            elseif active and (IsPauseMenuActive() or IsNuiFocused()) then
                Live.gizmo.close()
            elseif active then
                draw()
                local ok, why = pcall(input)
                if not ok then say(tostring(why)) end
            end
            near = shapes()
        end
        Wait((active or near) and 0 or 250)
    end
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then clear() end
end)
