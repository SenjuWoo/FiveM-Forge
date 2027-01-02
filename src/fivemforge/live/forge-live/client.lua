-- The game half of `fivemforge live`: answers questions of the server half, and only those.

-- A server kicks a player who sends more than 128 KB of events or 150 latent pieces of 2 KB in a second. This speed is below both.
local BYTES_PER_SECOND = 120000
local LARGE, MAX_PICTURE = 32 * 1024, 8 * 1024 * 1024

local ops = {}

function ops.lua(args)
    return Live.run(args.code)
end

local function rotToDir(rot)
    local pitch = math.rad(rot.x)
    local yaw = math.rad(rot.z)
    local cp = math.abs(math.cos(pitch))
    return vector3(-math.sin(yaw) * cp, math.cos(yaw) * cp, math.sin(pitch))
end

local ENTITY_KINDS = { 'ped', 'vehicle', 'object' }

function ops.look(near)
    local ped = PlayerPedId()
    local camPos = GetGameplayCamCoord()
    local camRot = GetGameplayCamRot(2)
    local dir = rotToDir(camRot)
    local far = camPos + dir * 150.0
    local handle = StartExpensiveSynchronousShapeTestLosProbe(camPos.x, camPos.y, camPos.z, far.x, far.y, far.z, -1, ped, 7)
    local _, hit, endCoords, normal, entity = GetShapeTestResult(handle)
    local hitBool = hit == 1 or hit == true
    local p = hitBool and endCoords or GetEntityCoords(ped)
    local interior = GetInteriorAtCoords(p.x, p.y, p.z)
    local out = {
        hit = hitBool,
        pos = Live.pos(p),
        normal = hitBool and Live.pos(normal) or nil,
        distance = hitBool and Live.round(#(endCoords - camPos), 2) or nil,
        cam_pos = Live.pos(camPos),
        cam_rot = Live.pos(camRot),
        interior = interior ~= 0 and interior or nil,
        player_room = GetRoomKeyFromEntity(ped) ~= 0 and GetRoomKeyFromEntity(ped) or nil, -- of the player, not of the point
        zone = GetNameOfZone(p.x, p.y, p.z),
        street = GetStreetNameFromHashKey(GetStreetNameAtCoord(p.x, p.y, p.z)),
    }
    if hitBool and entity and entity ~= 0 and DoesEntityExist(entity) then
        local etype = GetEntityType(entity)
        out.entity = {
            model = GetEntityModel(entity) & 0xffffffff,
            kind = ENTITY_KINDS[etype] or 'unknown',
            pos = Live.pos(GetEntityCoords(entity)),
            heading = Live.round(GetEntityHeading(entity), 1),
            net = NetworkGetEntityIsNetworked(entity) and NetworkGetNetworkIdFromEntity(entity) or nil,
            name = GetEntityArchetypeName(entity),
            script = GetEntityScript(entity),
            handle = near == true and entity or nil, -- for scripts here; it means nothing outside of this game
        }
        if out.entity.name == '' then out.entity.name = nil end
        if out.entity.script == '' then out.entity.script = nil end
    end
    return out
end

Live.look = ops.look

-- An event as this player's own game would send it, so that `source` on the server is a real player.
function ops.event(args)
    for _, call in ipairs(args.calls) do
        local values = {}
        for i = 1, call.n do values[i] = Live.value(call[tostring(i)]) end
        TriggerServerEvent(args.name, table.unpack(values, 1, call.n))
        Wait(args.pause or 0)
    end
    return { sent = #args.calls }
end

function ops.place(args)
    return Live.place(args, ops.look)
end

function ops.where()
    local ped = PlayerPedId()
    local coords = GetEntityCoords(ped)
    local vehicle = GetVehiclePedIsIn(ped, false)
    local model = vehicle ~= 0 and GetEntityModel(vehicle)
    local interior = GetInteriorFromEntity(ped)
    return {
        pos = Live.pos(coords), heading = Live.round(GetEntityHeading(ped), 1),
        zone = GetNameOfZone(coords.x, coords.y, coords.z), street = GetStreetNameFromHashKey(GetStreetNameAtCoord(coords.x, coords.y, coords.z)),
        interior = interior ~= 0 and interior or nil, room = interior ~= 0 and GetRoomKeyFromEntity(ped) or nil,
        vehicle = model and { model = model & 0xffffffff, name = GetDisplayNameFromVehicleModel(model) } or nil,
        build = GetGameBuildNumber(),
    }
end

local function groundAt(x, y)
    for z = 1000.0, 0.0, -25.0 do
        RequestCollisionAtCoord(x, y, z)
        SetEntityCoordsNoOffset(PlayerPedId(), x, y, z, false, false, false)
        Wait(20)
        local found, ground = GetGroundZFor_3dCoord(x, y, z, false)
        if found then return ground end
    end
end

function ops.tp(args)
    local ped = PlayerPedId()
    if args.waypoint then
        local blip = GetFirstBlipInfoId(8)
        if not DoesBlipExist(blip) then error('there is no waypoint on the map', 0) end
        local c = GetBlipInfoIdCoord(blip)
        args.x, args.y, args.z = c.x, c.y, nil
    end
    local x, y = tonumber(args.x), tonumber(args.y)
    if not x or not y then error('no coordinates', 0) end
    x, y = x + 0.0, y + 0.0

    local vehicle = GetVehiclePedIsIn(ped, false)
    local entity = vehicle ~= 0 and GetPedInVehicleSeat(vehicle, -1) == ped and vehicle or ped
    local before = GetEntityCoords(ped)
    FreezeEntityPosition(entity, true)
    local z = tonumber(args.z)
    if not z then
        z = groundAt(x, y)
        if not z then
            SetPedCoordsKeepVehicle(ped, before.x, before.y, before.z)
            FreezeEntityPosition(entity, false)
            error('no ground found there; give z', 0)
        end
        z = z + 1.0
    end
    SetPedCoordsKeepVehicle(ped, x, y, z + 0.0)
    if args.heading then SetEntityHeading(entity, args.heading + 0.0) end
    local until_ = GetGameTimer() + 8000
    while not HasCollisionLoadedAroundEntity(entity) and GetGameTimer() < until_ do
        RequestCollisionAtCoord(x, y, z + 0.0)
        Wait(50)
    end
    FreezeEntityPosition(entity, false)
    return { pos = Live.pos(GetEntityCoords(ped)), loaded = HasCollisionLoadedAroundEntity(entity) and true or false }
end

-- What a model is, and a place for it in front of the player. The server cannot know the type of a vehicle model.
function ops.model(args)
    local hash = tonumber(args.model) or joaat(args.model)
    if not IsModelInCdimage(hash) or not IsModelValid(hash) then error(('the game has no model %s'):format(args.model), 0) end
    RequestModel(hash)
    local until_ = GetGameTimer() + 10000
    while not HasModelLoaded(hash) do
        if GetGameTimer() > until_ then error(('model %s did not load within 10 s'):format(args.model), 0) end
        Wait(50)
    end
    local ped = PlayerPedId()
    local spot = GetOffsetFromEntityInWorldCoords(ped, 0.0, 5.0, 0.0)
    local x, y, z = (tonumber(args.x) or spot.x) + 0.0, (tonumber(args.y) or spot.y) + 0.0, (tonumber(args.z) or spot.z) + 0.0
    local out = { hash = hash & 0xffffffff, x = x, y = y, z = z, heading = (tonumber(args.heading) or GetEntityHeading(ped)) + 0.0 }
    if IsModelAVehicle(hash) then
        -- only on this client and gone in the next line but one: it tells the type
        local probe = CreateVehicle(hash, x, y, z - 50.0, 0.0, false, false) -- forge: ignore CLEANUP
        out.kind, out.type = 'vehicle', GetVehicleType(probe)
        DeleteEntity(probe)
    elseif IsModelAPed(hash) then
        out.kind = 'ped'
    else
        out.kind = 'object'
    end
    SetModelAsNoLongerNeeded(hash)
    return out
end

function ops.enter(args)
    local until_ = GetGameTimer() + 10000
    while not NetworkDoesEntityExistWithNetworkId(args.net) do
        if GetGameTimer() > until_ then error('the vehicle did not reach this client', 0) end
        Wait(50)
    end
    local vehicle = NetworkGetEntityFromNetworkId(args.net)
    SetPedIntoVehicle(PlayerPedId(), vehicle, -1)
    return { inside = GetVehiclePedIsIn(PlayerPedId(), false) == vehicle }
end

-- ---- handling -------------------------------------------------------------------------------------------------

-- `at` is what the forge knows about the field: { class, kind }
local function readField(vehicle, field, at)
    field = field:match('[^.]+$')
    if at.kind == 'vector' then return Live.plain(GetVehicleHandlingVector(vehicle, at.class, field)) end
    if at.kind == 'float' then return Live.round(GetVehicleHandlingFloat(vehicle, at.class, field), 6) end
    return GetVehicleHandlingInt(vehicle, at.class, field)
end

local function writeField(vehicle, field, at, value)
    field = field:match('[^.]+$')
    if at.kind == 'vector' then
        SetVehicleHandlingVector(vehicle, at.class, field, vector3(value.x + 0.0, value.y + 0.0, value.z + 0.0))
    elseif at.kind == 'float' then
        SetVehicleHandlingFloat(vehicle, at.class, field, value + 0.0)
    else
        SetVehicleHandlingInt(vehicle, at.class, field, math.floor(value))
    end
end

local function near(a, b)
    if type(a) == 'table' and type(b) == 'table' then return near(a.x, b.x) and near(a.y, b.y) and near(a.z, b.z) end
    return type(a) == 'number' and type(b) == 'number' and math.abs(a - b) <= math.max(1e-4, math.abs(b) * 1e-4)
end

function ops.handling(args)
    local vehicle = GetVehiclePedIsIn(PlayerPedId(), false)
    if vehicle == 0 then error('the player sits in no vehicle', 0) end
    local out = { model = GetDisplayNameFromVehicleModel(GetEntityModel(vehicle)), fields = {}, changed = {} }
    for field, value in pairs(args.set or {}) do
        local was = readField(vehicle, field, args.fields[field])
        writeField(vehicle, field, args.fields[field], value)
        local now = readField(vehicle, field, args.fields[field])
        out.changed[field] = { was = was, now = now, taken = near(now, value) }
    end
    if next(out.changed) then ModifyVehicleTopSpeed(vehicle, 0.0) end
    for _, field in ipairs(args.get or {}) do out.fields[field] = readField(vehicle, field, args.fields[field]) end
    return out
end

-- ---- frames ------------------------------------------------------------------------------------------------------

function ops.frames(args)
    local seconds = math.min(tonumber(args.seconds) or 5, 60)
    local times, until_ = {}, GetGameTimer() + seconds * 1000
    while GetGameTimer() < until_ do
        Wait(0)
        times[#times + 1] = GetFrameTime() * 1000
    end
    table.sort(times)
    local sum = 0
    for _, t in ipairs(times) do sum = sum + t end
    local function at(share) return Live.round(times[math.max(1, math.ceil(#times * share))]) end
    return { frames = #times, fps = Live.round(#times * 1000 / sum, 1),
        frame_ms = { mean = Live.round(sum / #times), p95 = at(0.95), p99 = at(0.99), worst = at(1) },
        pos = Live.pos(GetEntityCoords(PlayerPedId())) }
end

-- ---- probe ---------------------------------------------------------------------------------------------------------

function ops.probe(args)
    if args.leave then
        ForgeProbe.leave()
        return { back = true }
    end
    return { steps = ForgeProbe.run(args.entry) }
end

function ops.show(args)
    local shown = ForgeProbe.show(args.entry, true)
    Wait(1500) -- the textures come after the model
    return { shown = shown }
end

-- ---- picture --------------------------------------------------------------------------------------------------------

local pictures, serial = {}, 0

local function takeShot(args)
    serial = serial + 1
    local id, done = serial, promise.new()
    pictures[id] = done
    SendNUIMessage({ shot = id, page = GetCurrentResourceName(),
        width = args.width or 1600, png = args.png and true or false, quality = args.quality or 0.85 })
    SetTimeout(12000, function()
        if pictures[id] then
            pictures[id] = nil
            done:resolve({ error = 'the page of this resource did not take the picture' })
        end
    end)
    local r = Citizen.Await(done)
    if r.error then error(r.error, 0) end
    if #r.image > MAX_PICTURE then error(('the picture has %d KB, too much to send; use .jpg or a smaller width'):format(#r.image // 1024), 0) end
    return { image = r.image, width = r.width, height = r.height, pos = Live.pos(GetEntityCoords(PlayerPedId())) }
end

function ops.shot(args)
    local cam
    if type(args.at) == 'table' and type(args.look) == 'table' then
        cam = CreateCam('DEFAULT_SCRIPTED_CAMERA', true)
        SetCamCoord(cam, args.at[1] + 0.0, args.at[2] + 0.0, args.at[3] + 0.0)
        PointCamAtCoord(cam, args.look[1] + 0.0, args.look[2] + 0.0, args.look[3] + 0.0)
        if args.fov then SetCamFov(cam, args.fov + 0.0) end
        -- the game loads the world around the player; a camera far away sees nothing until it is told to look there
        SetFocusPosAndVel(args.at[1] + 0.0, args.at[2] + 0.0, args.at[3] + 0.0, 0.0, 0.0, 0.0)
        RenderScriptCams(true, false, 0, true, false)
        local far = #(GetEntityCoords(PlayerPedId()) - vector3(args.at[1] + 0.0, args.at[2] + 0.0, args.at[3] + 0.0)) > 100.0
        Wait(far and 4000 or 250)
    end
    local ok, res = pcall(takeShot, args)
    if cam then
        RenderScriptCams(false, false, 0, true, false)
        DestroyCam(cam, false)
        ClearFocus()
    end
    if not ok then error(res, 0) end
    return res
end

RegisterCommand('pin', function(_, rawArgs)
    local note = table.concat(rawArgs or {}, ' ')
    local here = ops.where()
    local look = ops.look()
    local okShot, shotRes = pcall(takeShot, { width = 1280, quality = 0.82 })
    local payload = {
        note = note,
        pos = here.pos,
        heading = here.heading,
        zone = here.zone,
        street = here.street,
        interior = here.interior,
        room = here.room,
        look = look,
        image = okShot and shotRes.image or nil,
        width = okShot and shotRes.width or nil,
        height = okShot and shotRes.height or nil,
    }
    if #json.encode(payload) > LARGE then
        TriggerLatentServerEvent('forge-live:pin', BYTES_PER_SECOND, payload)
    else
        TriggerServerEvent('forge-live:pin', payload)
    end
    print(('^2[forge-live] pinned: %s^7'):format(note ~= '' and note or '(no note)'))
end, false)

local previewProp, previewPed, modelBefore

local function clearPreviewProp()
    if previewProp and DoesEntityExist(previewProp) then DeleteEntity(previewProp) end
    previewProp = nil
end

local function clearPreviewPed()
    if previewPed and DoesEntityExist(previewPed) then DeleteEntity(previewPed) end
    previewPed = nil
end

local function waitForModel(hash, timeoutMs)
    if not IsModelInCdimage(hash) then error('model is not in cdimage', 0) end
    RequestModel(hash)
    local stop = GetGameTimer() + (timeoutMs or 5000)
    while not HasModelLoaded(hash) do
        if GetGameTimer() > stop then error('model failed to load in time', 0) end
        Wait(10)
    end
end

function ops.attach(args)
    if args.clear then
        clearPreviewProp()
        return { ok = true, cleared = true }
    end
    local modelName = tostring(args.model or '')
    if modelName == '' then error('no prop model given', 0) end
    local boneId = tonumber(args.bone) or 28422
    local pos = type(args.pos) == 'table' and args.pos or { 0.0, 0.0, 0.0 }
    local rot = type(args.rot) == 'table' and args.rot or { 0.0, 0.0, 0.0 }
    local hash = joaat(modelName)
    waitForModel(hash, 5000)
    clearPreviewProp()
    local ped = PlayerPedId()
    local c = GetEntityCoords(ped)
    previewProp = CreateObject(hash, c.x, c.y, c.z, false, false, false)
    SetModelAsNoLongerNeeded(hash)
    AttachEntityToEntity(
        previewProp, ped, GetPedBoneIndex(ped, boneId),
        (tonumber(pos[1]) or 0.0) + 0.0, (tonumber(pos[2]) or 0.0) + 0.0, (tonumber(pos[3]) or 0.0) + 0.0,
        (tonumber(rot[1]) or 0.0) + 0.0, (tonumber(rot[2]) or 0.0) + 0.0, (tonumber(rot[3]) or 0.0) + 0.0,
        true, true, false, true, 1, true
    )
    return { ok = true, model = modelName, bone = boneId, pos = pos, rot = rot, handle = previewProp }
end

-- Closing the window makes the game ask the person whether they are sure; this does not. The answer leaves first.
function ops.quit()
    SetTimeout(500, function() QuitGame() end)
    return { ok = true }
end

-- The player becomes this ped. SetPlayerModel makes a new ped, so PlayerPedId() is asked again behind it.
local function wear(hash)
    SetPlayerModel(PlayerId(), hash)
    SetPedDefaultComponentVariation(PlayerPedId())
    SetModelAsNoLongerNeeded(hash)
end

function ops.ped(args)
    if args.clear then
        clearPreviewPed()
        local before = modelBefore
        if before then
            waitForModel(before, 5000)
            wear(before)
            modelBefore = nil
        end
        return { ok = true, cleared = true, player_model_back = before ~= nil }
    end
    local modelName = tostring(args.model or '')
    if modelName == '' then error('no ped model given', 0) end
    local hash = joaat(modelName)
    if not IsModelAPed(hash) then error('model is not a ped: ' .. modelName, 0) end
    waitForModel(hash, args.wear and 15000 or 5000)
    clearPreviewPed()
    if args.wear then
        modelBefore = modelBefore or GetEntityModel(PlayerPedId())
        wear(hash)
        return { ok = GetEntityModel(PlayerPedId()) == hash, model = modelName, worn = true }
    end
    local playerPed = PlayerPedId()
    local pc = GetEntityCoords(playerPed)
    local pHead = GetEntityHeading(playerPed)
    local rad = math.rad(pHead)
    local x, y, z, heading
    if type(args.at) == 'table' and #args.at >= 3 then
        x, y, z = args.at[1] + 0.0, args.at[2] + 0.0, args.at[3] + 0.0
        heading = (tonumber(args.at[4]) or (pHead + 180.0)) % 360.0
    else
        x = pc.x - math.sin(rad) * 2.2
        y = pc.y + math.cos(rad) * 2.2
        z = pc.z - 1.0
        heading = (pHead + 180.0) % 360.0
    end
    previewPed = CreatePed(4, hash, x, y, z, heading, false, false)
    SetModelAsNoLongerNeeded(hash)
    SetPedDefaultComponentVariation(previewPed)
    FreezeEntityPosition(previewPed, true)
    SetEntityInvincible(previewPed, true)
    SetBlockingOfNonTemporaryEvents(previewPed, true)
    if type(args.scenario) == 'string' and args.scenario ~= '' then
        TaskStartScenarioInPlace(previewPed, args.scenario, 0, true)
    elseif type(args.dict) == 'string' and args.dict ~= '' and type(args.anim) == 'string' and args.anim ~= '' then
        local stop = GetGameTimer() + 5000
        if DoesAnimDictExist(args.dict) then
            RequestAnimDict(args.dict)
            while not HasAnimDictLoaded(args.dict) and GetGameTimer() < stop do Wait(10) end
        end
        if not HasAnimDictLoaded(args.dict) then
            clearPreviewPed()
            error(('the game did not load the animation dictionary %s'):format(args.dict), 0)
        end
        TaskPlayAnim(previewPed, args.dict, args.anim, 8.0, -8.0, -1, 1, 0.0, false, false, false)
        RemoveAnimDict(args.dict)
    end
    return {
        ok = true,
        model = modelName,
        pos = Live.pos(GetEntityCoords(previewPed)),
        heading = Live.round(heading, 1),
        scenario = args.scenario ~= '' and args.scenario or nil,
        anim = (args.dict ~= '' and args.anim ~= '') and (args.dict .. ' ' .. args.anim) or nil,
    }
end

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then
        clearPreviewProp()
        clearPreviewPed()
    end
end)

RegisterNUICallback('shot', function(data, cb)
    local done = pictures[data.id]
    if done then
        pictures[data.id] = nil
        done:resolve({ error = data.error, image = data.image, width = data.width, height = data.height })
    end
    cb('ok')
end)

-- ---- the way in -------------------------------------------------------------------------------------------------------

RegisterNetEvent('forge-live:ask', function(id, op, args)
    if source ~= 65535 or not ops[op] then return end -- 65535 is the server; other scripts here cannot ask
    local ok, value = pcall(ops[op], args or {})
    local failed = not ok and tostring(value) or nil
    if ok and #json.encode(value) > LARGE then
        TriggerLatentServerEvent('forge-live:answer', BYTES_PER_SECOND, id, value, nil)
    else
        TriggerServerEvent('forge-live:answer', id, ok and value or nil, failed)
    end
end)
