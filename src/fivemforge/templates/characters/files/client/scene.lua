-- The place where the character stands while the player chooses. Scene.leave is the only way out and undoes everything.
Scene = {}

local camera

local function fadeOut()
    if IsScreenFadedOut() then return end
    DoScreenFadeOut(500)
    while not IsScreenFadedOut() do Wait(0) end
end

---Puts the ped somewhere, alive and frozen, and waits until there is ground below it.
---@param at vector4
local function place(at)
    RequestCollisionAtCoord(at.x, at.y, at.z)
    NetworkResurrectLocalPlayer(at.x, at.y, at.z, at.w, 0, false)
    local ped = PlayerPedId()
    SetEntityCoordsNoOffset(ped, at.x, at.y, at.z, false, false, false)
    SetEntityHeading(ped, at.w)
    FreezeEntityPosition(ped, true)

    local stop = GetGameTimer() + 5000
    while not HasCollisionLoadedAroundEntity(ped) and GetGameTimer() < stop do Wait(0) end
end

---@return boolean
function Scene.isOpen() return camera ~= nil end

---Needed again after a change of the model, which makes a new ped, and after the editor, which takes the camera away.
function Scene.hold()
    RenderScriptCams(true, false, 0, true, false)
    DisplayRadar(false)
    local ped = PlayerPedId()
    FreezeEntityPosition(ped, true)
    SetEntityInvincible(ped, true)
    SetEntityHeading(ped, Config.Scene.Ped.w)
end

---The screen stays black: fade in when there is something to see.
function Scene.enter()
    if camera then return end

    fadeOut()
    local view = Config.Scene.Camera
    camera = CreateCamWithParams('DEFAULT_SCRIPTED_CAMERA', view.x, view.y, view.z, 0.0, 0.0, view.w, 40.0, false, 2)
    SetCamActive(camera, true)
    place(Config.Scene.Ped)
    Scene.hold()
end

---@param at vector4? where the character begins; without it the player stays where they are
function Scene.leave(at)
    if not camera then return end

    if at then
        fadeOut()
        place(at)
    end
    RenderScriptCams(false, false, 0, true, false)
    DestroyCam(camera, false)
    camera = nil
    DisplayRadar(true)

    local ped = PlayerPedId()
    SetEntityInvincible(ped, false)
    FreezeEntityPosition(ped, false)
    DoScreenFadeIn(500)
end

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then Scene.leave() end
end)
