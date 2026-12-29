-- Shows the cameras near the player; measuring and fines happen on the server.
local config <const> = Config.SpeedCamera
local points, blips = {}, {}

---@param point table
local function build(point)
    if not config.model or point.object then return end
    local model = joaat(config.model)
    if not pcall(lib.requestModel, model) or not point.near then return end
    local _, ground = GetGroundZFor_3dCoord(point.coords.x, point.coords.y, point.coords.z + 1.0, false)
    point.object = CreateObjectNoOffset(model, point.coords.x, point.coords.y, ground ~= 0.0 and ground or point.coords.z - 1.0, false, false, false)
    SetEntityHeading(point.object, point.heading)
    FreezeEntityPosition(point.object, true)
    SetModelAsNoLongerNeeded(model)
end

---@param point table
local function clear(point)
    point.near = false
    if point.object then DeleteEntity(point.object) end
    point.object = nil
end

---@param cameras { x: number, y: number, z: number, h: number, limit: integer }[]?
local function show(cameras)
    for _, point in ipairs(points) do
        clear(point)
        point:remove()
    end
    for _, blip in ipairs(blips) do RemoveBlip(blip) end
    points, blips = {}, {}
    for index, camera in ipairs(cameras or {}) do
        local at = vector3(camera.x, camera.y, camera.z)
        points[index] = lib.points.new({ coords = at, distance = 120.0, heading = camera.h })
        points[index].onEnter = function(point)
            point.near = true
            build(point)
        end
        points[index].onExit = clear
        if config.blips then
            local blip = AddBlipForCoord(at.x, at.y, at.z)
            SetBlipSprite(blip, 184)
            SetBlipScale(blip, 0.6)
            SetBlipAsShortRange(blip, true)
            BeginTextCommandSetBlipName('STRING')
            AddTextComponentSubstringPlayerName(locale('camera_blip', camera.limit))
            EndTextCommandSetBlipName(blip)
            blips[index] = blip
        end
    end
end

AddStateBagChangeHandler('{{ident}}_cameras', 'global', function(_, _, cameras) show(cameras) end)
show(GlobalState['{{ident}}_cameras'])

RegisterNetEvent('{{name}}:cameraFlash', function(index)
    local point = points[index]
    if not point then return end
    PlaySoundFrontend(-1, 'Camera_Shoot', 'Phone_Soundset_Franklin', true)
    local till = GetGameTimer() + 160
    while GetGameTimer() < till do
        DrawLightWithRange(point.coords.x, point.coords.y, point.coords.z + 3.0, 255, 250, 235, 45.0, 12.0)
        Wait(0)
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then show() end
end)
