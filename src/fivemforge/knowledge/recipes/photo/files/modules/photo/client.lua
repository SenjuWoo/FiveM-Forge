local config <const> = Config.Photo
local on = false

-- Controls by what they do, so they follow the player's own keys.
local LOOK_X <const>, LOOK_Y <const>, SIDE <const>, FORWARD <const>, BACK <const>, UP <const>, DOWN <const> = 1, 2, 30, 32, 33, 22, 36
local FAST <const>, NEARER <const>, FURTHER <const>, LOOK <const>, HELP <const>, LEAVE <const> = 21, 15, 14, 47, 74, 177
local TALK <const> = 249

local made <const> = {}

---Makes the look the first time. The game keeps it until the player leaves the server, so one from before a restart is emptied first.
---@param index integer
local function setLook(index)
    local values = config.looks[index]
    if not next(values) then return ClearExtraTimecycleModifier() end
    local name = ('{{ident}}_photo_%d'):format(index)
    if not made[index] then
        if GetTimecycleModifierIndexByName(name) ~= -1 then
            for i = GetTimecycleModifierVarCount(name) - 1, 0, -1 do RemoveTimecycleModifierVar(name, GetTimecycleModifierVarNameByIndex(name, i)) end
        elseif CreateTimecycleModifier(name) == -1 then
            return
        end
        made[index] = true
        for key, value in pairs(values) do SetTimecycleModifierVar(name, key, value + 0.0, 0.0) end
    end
    SetExtraTimecycleModifier(name) -- the second place: the look of the weather or a room stays in the first
end

---@param from vector3
---@param to vector3
---@param ped integer
---@return boolean
local function wall(from, to, ped)
    local ahead = to + (to - from) / #(to - from) * 0.3
    local ray = StartExpensiveSynchronousShapeTestLosProbe(from.x, from.y, from.z, ahead.x, ahead.y, ahead.z, 1 | 16, ped, 4)
    local _, hit = GetShapeTestResult(ray)
    return hit == true or hit == 1
end

---@param more integer
---@param less integer
---@return number
local function axis(more, less) return (IsDisabledControlPressed(0, more) and 1.0 or 0.0) - (IsDisabledControlPressed(0, less) and 1.0 or 0.0) end

---@param show boolean
local function help(show)
    if show then lib.showTextUI(locale('photo_keys'), { position = 'bottom-center' }) else lib.hideTextUI() end
end

local function photo()
    local ped = PlayerPedId()
    local health, at, turn = GetEntityHealth(ped), GetGameplayCamCoord(), GetGameplayCamRot(2)
    local yaw, tilt, zoom, look, text = turn.z, turn.x, 50.0, 1, true
    local cam = CreateCamWithParams('DEFAULT_SCRIPTED_CAMERA', at.x, at.y, at.z, tilt, 0.0, yaw, zoom, true, 2)
    RenderScriptCams(true, true, 400, true, false)
    if not IsPedInAnyVehicle(ped, false) then FreezeEntityPosition(ped, true) end
    help(true)

    while on and PlayerPedId() == ped and GetEntityHealth(ped) >= health do -- somebody who is hit gets the view back
        DisableAllControlActions(0)
        EnableControlAction(0, TALK, true)
        HideHudAndRadarThisFrame()
        local step, fine = GetFrameTime(), zoom / 50.0
        yaw = yaw - GetDisabledControlNormal(0, LOOK_X) * 5.0 * fine
        tilt = math.max(-89.0, math.min(89.0, tilt - GetDisabledControlNormal(0, LOOK_Y) * 5.0 * fine))
        zoom = math.max(8.0, math.min(90.0, zoom + axis(FURTHER, NEARER) * 60.0 * step))
        if IsDisabledControlJustPressed(0, LEAVE) then break end
        if IsDisabledControlJustPressed(0, LOOK) then
            look = look % #config.looks + 1
            setLook(look)
        end
        if IsDisabledControlJustPressed(0, HELP) then
            text = not text
            help(text)
        end

        local angle, ahead, side = math.rad(yaw), axis(FORWARD, BACK), GetDisabledControlNormal(0, SIDE)
        local way = vector3(-math.sin(angle) * ahead + math.cos(angle) * side, math.cos(angle) * ahead + math.sin(angle) * side, axis(UP, DOWN))
        if #way > 0.01 then
            local to = at + way * (config.speed * (IsDisabledControlPressed(0, FAST) and 3.0 or 1.0) * step)
            local home = GetEntityCoords(ped)
            local fits = #(to - home) <= config.range or #(to - home) < #(at - home)
            if fits and not wall(at, to, ped) then at = to end
        end
        SetCamCoord(cam, at.x, at.y, at.z)
        SetCamRot(cam, tilt, 0.0, yaw, 2)
        SetCamFov(cam, zoom)
        Wait(0)
    end

    on = false
    help(false)
    ClearExtraTimecycleModifier()
    RenderScriptCams(false, true, 400, true, false)
    DestroyCam(cam, false)
    FreezeEntityPosition(PlayerPedId(), false)
end

RegisterNetEvent('{{name}}:photo', function()
    on = not on -- the command a second time ends it
    if on then photo() end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() or not on then return end
    ClearExtraTimecycleModifier()
    RenderScriptCams(false, false, 0, true, false)
    FreezeEntityPosition(PlayerPedId(), false)
    lib.hideTextUI()
end)
