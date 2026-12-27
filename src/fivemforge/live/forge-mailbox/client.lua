-- Staff-only client half of `fivemforge server mailbox`.
-- Responds only to requests forwarded by server.lua after an ACE check.

local LARGE, MAX_PICTURE = 32 * 1024, 8 * 1024 * 1024
local BYTES_PER_SECOND = 120000
local pictures, serial = {}, 0

local function runCode(code)
    if type(code) ~= 'string' or code == '' then error('code is empty', 0) end
    local out = {}
    local env = setmetatable({
        print = function(...)
            local parts = {}
            for i = 1, select('#', ...) do parts[i] = tostring(select(i, ...)) end
            out[#out + 1] = table.concat(parts, '\t')
        end,
    }, { __index = _G })
    local chunk, err = load(code, '=(mailbox)', 't', env)
    if not chunk then error(err, 0) end
    local res = table.pack(xpcall(chunk, debug.traceback))
    if not res[1] then error(tostring(res[2]), 0) end
    local value = res.n >= 2 and res[2] or nil
    if type(value) == 'function' or type(value) == 'userdata' or type(value) == 'thread' then
        value = tostring(value)
    end
    return { value = value, output = out }
end

local function takeShot(args)
    serial = serial + 1
    local id, done = serial, promise.new()
    pictures[id] = done
    SendNUIMessage({
        shot = id,
        page = GetCurrentResourceName(),
        width = args.width or 1280,
        png = args.png and true or false,
        quality = args.quality or 0.85,
    })
    SetTimeout(12000, function()
        if pictures[id] then
            pictures[id] = nil
            done:resolve({ error = 'the page of this resource did not take the picture' })
        end
    end)
    local r = Citizen.Await(done)
    if r.error then error(r.error, 0) end
    if #r.image > MAX_PICTURE then
        error(('the picture has %d KB, too much to send; use .jpg or a smaller width'):format(#r.image // 1024), 0)
    end
    local pos = GetEntityCoords(PlayerPedId())
    return { image = r.image, width = r.width, height = r.height, pos = { pos.x, pos.y, pos.z } }
end

RegisterNUICallback('shot', function(data, cb)
    cb({})
    local p = data and pictures[data.id]
    if not p then return end
    pictures[data.id] = nil
    p:resolve(data)
end)

RegisterNetEvent('forge-mailbox:ask', function(id, op, args)
    local ok, res = pcall(function()
        if op == 'lua' then return runCode(args and args.code) end
        if op == 'shot' then return takeShot(args or {}) end
        error(('unknown client op: %s'):format(tostring(op)), 0)
    end)
    local payload = ok and res or nil
    local err = (not ok) and tostring(res) or nil
    local encoded = ok and json.encode(payload) or ''
    if ok and #encoded > LARGE then
        TriggerLatentServerEvent('forge-mailbox:answer', BYTES_PER_SECOND, id, payload, err)
    else
        TriggerServerEvent('forge-mailbox:answer', id, payload, err)
    end
end)
