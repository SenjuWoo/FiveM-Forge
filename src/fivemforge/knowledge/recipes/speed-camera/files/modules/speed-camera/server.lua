-- The server measures: it knows every vehicle, its speed and who sits at the wheel.
local config <const> = Config.SpeedCamera
local LOOK_MS <const> = 400 -- at 200 km/h that is 22 m, less than a camera sees
local FACTOR <const> = config.unit == 'mph' and 2.236936 or 3.6 -- from metres a second

local cameras = json.decode(GetResourceKvpString('cameras') or '[]') ---@type { x: number, y: number, z: number, h: number, limit: integer }[]
local seen = {} ---@type table<integer, table<integer, integer>> player = camera = when

local function publish() GlobalState['{{ident}}_cameras'] = cameras end

local function save()
    SetResourceKvp('cameras', json.encode(cameras))
    seen = {}
    publish()
end

---@param src integer
---@param text string
---@param kind string
local function tell(src, text, kind) TriggerClientEvent('ox_lib:notify', src, { description = text, type = kind }) end

---@param over number
---@return integer? price of the highest step that was reached
local function fineFor(over)
    local price, step = nil, -1
    for _, fine in ipairs(config.fines) do
        if over >= fine.over and fine.over > step then price, step = fine.price, fine.over end
    end
    return price
end

---@param src integer
---@return boolean
local function exempt(src)
    local job = Framework.job(src)
    if not job or not job.duty then return false end
    for _, name in ipairs(config.free) do
        if name == job.name then return true end
    end
    return false
end

---@param src integer
---@param index integer
---@param speed number
local function flash(src, index, speed)
    local camera, now = cameras[index], os.time()
    local mine = seen[src] or {}
    seen[src] = mine
    if now - (mine[index] or 0) < config.rest then return end
    local price = fineFor(speed - camera.limit)
    if not price or not Framework.charId(src) or exempt(src) then return end
    mine[index] = now
    TriggerClientEvent('{{name}}:cameraFlash', src, index)
    local paid = Reward.take(src, { bank = price }, 'speeding') or Reward.take(src, { cash = price }, 'speeding')
    tell(src, locale(paid and 'camera_fine' or 'camera_warning', math.floor(speed + 0.5), config.unit == 'mph' and 'mph' or 'km/h', camera.limit, price), 'error')
end

CreateThread(function()
    while true do
        Wait(#cameras > 0 and LOOK_MS or 2000)
        for _, player in ipairs(#cameras > 0 and GetPlayers() or {}) do
            local src = tonumber(player) --[[@as integer]]
            local ped = GetPlayerPed(src)
            local vehicle = ped ~= 0 and GetVehiclePedIsIn(ped, false) or 0
            if vehicle ~= 0 and GetPedInVehicleSeat(vehicle, -1) == ped then
                local at, speed = GetEntityCoords(vehicle), GetEntitySpeed(vehicle) * FACTOR
                for index, camera in ipairs(cameras) do
                    if speed > camera.limit and #(at - vector3(camera.x, camera.y, camera.z)) <= config.radius then flash(src, index, speed) end
                end
            end
        end
    end
end)

RegisterCommand(config.command, function(src, args)
    if src == 0 or not IsPlayerAceAllowed(src, config.staff) then return end
    local limit = Guard.int(tonumber(args[1]), 0, 400)
    if not limit then return tell(src, locale('camera_how', config.command), 'inform') end
    local ped = GetPlayerPed(src)
    local at = GetEntityCoords(ped)
    if limit > 0 then
        cameras[#cameras + 1] = { x = at.x, y = at.y, z = at.z, h = GetEntityHeading(ped), limit = limit }
        save()
        return tell(src, locale('camera_up', limit), 'success')
    end
    local nearest, best = nil, 30.0
    for index, camera in ipairs(cameras) do
        local distance = #(at - vector3(camera.x, camera.y, camera.z))
        if distance < best then nearest, best = index, distance end
    end
    if not nearest then return tell(src, locale('camera_none'), 'inform') end
    table.remove(cameras, nearest)
    save()
    tell(src, locale('camera_gone'), 'success')
end, false)

AddEventHandler('playerDropped', function() seen[source] = nil end)
publish()
