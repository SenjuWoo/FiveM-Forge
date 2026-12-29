local config <const> = Config.Drone
local flying = false

-- Controls by what they do, so they follow the player's own keys: walk, jump, duck, wheel, G, Backspace.
local FORWARD <const>, SIDE <const>, UP <const>, DOWN <const> = 32, 30, 22, 36
local BACK <const>, NEARER <const>, FURTHER <const>, VIEW <const>, LAND <const> = 33, 15, 14, 47, 177
local LOOK_X <const>, LOOK_Y <const> = 1, 2

---@param view integer 0 normal, 1 night, 2 heat
local function setView(view)
    SetNightvision(view == 1)
    SetSeethrough(view == 2)
end

---@param drone integer
local function fly(drone)
    local ped = PlayerPedId()
    local cam = CreateCam('DEFAULT_SCRIPTED_CAMERA', true)
    local turn, tilt, zoom, view = GetEntityHeading(ped), -10.0, 50.0, 0
    local ends, shown = GetGameTimer() + config.battery * 1000, -1
    AttachCamToEntity(cam, drone, 0.0, 0.0, -0.15, true)
    RenderScriptCams(true, true, 500, true, false)
    FreezeEntityPosition(ped, true)
    lib.showTextUI(locale('drone_keys'), { position = 'bottom-center' })

    while flying and DoesEntityExist(drone) and not IsEntityDead(ped) do
        DisableAllControlActions(0)
        EnableControlAction(0, 249, true) -- talking goes on
        local step = GetFrameTime()
        turn = turn - GetDisabledControlNormal(0, LOOK_X) * 6.0 * (zoom / 50.0)
        tilt = math.max(-89.0, math.min(30.0, tilt - GetDisabledControlNormal(0, LOOK_Y) * 6.0 * (zoom / 50.0)))
        if IsDisabledControlPressed(0, NEARER) then zoom = math.max(10.0, zoom - 60.0 * step) end
        if IsDisabledControlPressed(0, FURTHER) then zoom = math.min(70.0, zoom + 60.0 * step) end
        if config.views and IsDisabledControlJustPressed(0, VIEW) then
            view = (view + 1) % 3
            setView(view)
        end
        if IsDisabledControlJustPressed(0, LAND) then break end

        local ahead = (IsDisabledControlPressed(0, FORWARD) and 1.0 or 0.0) - (IsDisabledControlPressed(0, BACK) and 1.0 or 0.0)
        local side = GetDisabledControlNormal(0, SIDE)
        local up = (IsDisabledControlPressed(0, UP) and 1.0 or 0.0) - (IsDisabledControlPressed(0, DOWN) and 1.0 or 0.0)
        local angle = math.rad(turn)
        local move = vector3(-math.sin(angle) * ahead + math.cos(angle) * side, math.cos(angle) * ahead + math.sin(angle) * side, up * 0.6)
        local here, home = GetEntityCoords(drone), GetEntityCoords(ped)
        if #(here + move - home) > config.range and #(here + move - home) > #(here - home) then move = vector3(0.0, 0.0, 0.0) end
        if NetworkHasControlOfEntity(drone) then
            -- a speed and not a position: the drone stops at walls by itself
            SetEntityVelocity(drone, move.x * config.speed, move.y * config.speed, move.z * config.speed + 0.1)
            SetEntityRotation(drone, -ahead * 8.0, side * 8.0, turn, 2, true)
        else
            NetworkRequestControlOfEntity(drone)
        end
        SetCamRot(cam, tilt, 0.0, turn, 2)
        SetCamFov(cam, zoom)
        SetFocusEntity(drone) -- the world is loaded around the drone, not around the pilot

        local left = (ends - GetGameTimer()) // 1000
        if left <= 0 then break end
        if left ~= shown then
            shown = left
            lib.showTextUI(('%s  \n%s'):format(locale('drone_state', left * 100 // config.battery, math.floor(#(here - home))), locale('drone_keys')), { position = 'bottom-center' })
        end
        Wait(0)
    end

    flying = false
    lib.hideTextUI()
    setView(0)
    ClearFocus()
    RenderScriptCams(false, true, 500, true, false)
    DestroyCam(cam, false)
    FreezeEntityPosition(ped, false)
    TriggerServerEvent('{{name}}:droneLand')
end

RegisterNetEvent('{{name}}:drone', function(net)
    if not net then
        flying = false
        return
    end
    if flying then return end
    local till = GetGameTimer() + 5000
    while not NetworkDoesNetworkIdExist(net) and GetGameTimer() < till do Wait(50) end
    if not NetworkDoesNetworkIdExist(net) then return TriggerServerEvent('{{name}}:droneLand') end
    local drone = NetToObj(net)
    SetEntityHasGravity(drone, false)
    ActivatePhysics(drone)
    flying = true
    fly(drone)
end)

if config.command then
    RegisterCommand(config.command, function() TriggerServerEvent('{{name}}:droneStart') end, false)
end

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() or not flying then return end
    setView(0)
    ClearFocus()
    RenderScriptCams(false, false, 0, true, false)
    FreezeEntityPosition(PlayerPedId(), false)
    lib.hideTextUI()
end)
