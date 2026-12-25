-- Camera shots and original cutscenes with one way out: whatever happens, Scene gives the game back.
--   Scene.play({ { pos = vector3(...), look = vector3(...), fov = 50.0, ms = 6000, to = { pos = ..., look = ..., fov = 35.0 } }, ... })
--   Scene.cutscene('mp_int_mcs_5_alt1', { MP_1 = PlayerPedId() })
-- Both wait until the scene is over and return true, or false and the reason. Call them from a thread.
Scene = {}

local FAR <const> = 150.0 -- metres from the player from which the world has to be loaded around the camera
local LOAD_MS <const> = 8000
local SKIP_CONTROL <const> = 194 -- INPUT_FRONTEND_RRIGHT: backspace, B on a pad

local active ---@type { cams: integer[], cutscene: boolean, skip: boolean?, why: string? }?

---Gives everything back. No Wait in here: it also runs while the resource stops.
---@param ease integer ms the camera takes back to the player
local function finish(ease)
    local scene = active
    if not scene then return end
    active = nil

    if scene.cutscene then
        if IsCutsceneActive() then StopCutsceneImmediately() end
        RemoveCutscene()
    end
    RenderScriptCams(false, ease > 0, ease, true, false)
    for _, cam in ipairs(scene.cams) do DestroyCam(cam, false) end
    NewLoadSceneStop()
    ClearFocus()
    DisplayRadar(true)
    FreezeEntityPosition(PlayerPedId(), false)
    if not IsScreenFadedIn() then DoScreenFadeIn(500) end
end

---Runs fn as the only scene. An error inside ends the scene like any other reason.
---@param fn fun(scene: table)
---@return boolean finished, string? why
local function run(fn)
    if active then return false, 'busy' end
    local scene = { cams = {}, cutscene = false }
    active = scene
    local ok, err = pcall(fn, scene)
    if active == scene then finish(ok and not scene.why and 800 or 0) end
    if not ok then
        print(('^1scene: %s^7'):format(err))
        return false, 'error'
    end
    return not scene.why, scene.why
end

---Waits until ready() or, without it, until the time is over. False when the time ran out first or the scene ended; scene.why tells which.
---@param scene table
---@param ms integer
---@param ready? fun(): boolean
---@return boolean
local function waitFor(scene, ms, ready)
    local stop = GetGameTimer() + ms
    while active == scene do
        if IsEntityDead(PlayerPedId()) then
            scene.why = 'dead'
            return false
        end
        if scene.skip then
            DisableAllControlActions(0)
            if IsDisabledControlJustPressed(0, SKIP_CONTROL) then
                scene.why = 'skipped'
                return false
            end
        end
        if ready and ready() then return true end
        if GetGameTimer() >= stop then return not ready end
        Wait(0)
    end
    scene.why = scene.why or 'stopped'
    return false
end

local function camera(scene, view)
    local cam = CreateCamWithParams('DEFAULT_SCRIPTED_CAMERA', view.pos.x, view.pos.y, view.pos.z, 0.0, 0.0, 0.0, view.fov or 50.0, false, 2)
    if view.look then PointCamAtCoord(cam, view.look.x, view.look.y, view.look.z) end
    if view.rot then SetCamRot(cam, view.rot.x, view.rot.y, view.rot.z, 2) end
    scene.cams[#scene.cams + 1] = cam
    return cam
end

---@param shots { pos: vector3, look: vector3?, rot: vector3?, fov: number?, ms: integer, to: table?, load: number? }[]
---@param options? { skip: boolean? } skip = false: the player has to watch it
---@return boolean finished, string? why skipped, dead, stopped, busy or error
function Scene.play(shots, options)
    return run(function(scene)
        scene.skip = not options or options.skip ~= false
        DisplayRadar(false)
        FreezeEntityPosition(PlayerPedId(), true)

        for i, shot in ipairs(shots) do
            local far = #(GetEntityCoords(PlayerPedId()) - shot.pos) > FAR
            if far then -- the cut to a place that is not loaded happens behind black
                DoScreenFadeOut(300)
                if not waitFor(scene, 400) then return end
                SetFocusPosAndVel(shot.pos.x, shot.pos.y, shot.pos.z, 0.0, 0.0, 0.0)
                NewLoadSceneStartSphere(shot.pos.x, shot.pos.y, shot.pos.z, shot.load or 80.0, 0)
                waitFor(scene, LOAD_MS, IsNewLoadSceneLoaded) -- not loaded in time: show what is there
                if scene.why then return end
                NewLoadSceneStop()
            elseif i > 1 then
                ClearFocus()
            end

            local ease = i == 1 and not far
            local from = camera(scene, shot)
            SetCamActive(from, true)
            RenderScriptCams(true, ease, ease and 800 or 0, true, false)
            if shot.to then
                local to = camera(scene, { pos = shot.to.pos or shot.pos, look = shot.to.look or shot.look, rot = shot.to.rot or shot.rot, fov = shot.to.fov or shot.fov })
                SetCamActiveWithInterp(to, from, shot.ms, 1, 1)
            end
            if not IsScreenFadedIn() then DoScreenFadeIn(500) end
            if not waitFor(scene, shot.ms) then return end
        end
    end)
end

---Plays one of the game's own cutscenes on this client. Names: fivemforge data cutscenes.
---@param name string
---@param roles table<string, integer> handle in the cutscene (MP_1, ...) = ped or vehicle
---@param options? { origin: vector4?, skip: boolean? }
---@return boolean finished, string? why not_found, or as in Scene.play
function Scene.cutscene(name, roles, options)
    return run(function(scene)
        options = options or {}
        scene.skip = options.skip ~= false
        scene.cutscene = true
        DoScreenFadeOut(300)
        if not waitFor(scene, 400) then return end

        local function reach(ms, ready)
            if waitFor(scene, ms, ready) then return true end
            scene.why = scene.why or 'not_found'
            return false
        end

        RequestCutscene(name, 8)
        if not reach(LOAD_MS, CanRequestAssetsForCutsceneEntity) then return end
        for handle, entity in pairs(roles) do
            SetCutsceneEntityStreamingFlags(handle, 0, 1)
            if IsEntityAPed(entity) then SetCutscenePedComponentVariationFromPed(handle, entity, 0) end
        end
        if not reach(LOAD_MS, HasCutsceneLoaded) then return end

        for handle, entity in pairs(roles) do RegisterEntityForCutscene(entity, handle, 0, 0, 0) end
        local o = options.origin
        if o then SetCutsceneOrigin(o.x, o.y, o.z, o.w, 0) end
        StartCutscene(4)
        if not reach(2000, IsCutscenePlaying) then return end
        DoScreenFadeIn(300)
        waitFor(scene, GetCutsceneTotalDuration() + 5000, HasCutsceneFinished)
    end)
end

---Ends the running scene from outside.
function Scene.stop()
    if active then
        active.why = 'stopped'
        finish(0)
    end
end

---@return boolean
function Scene.running() return active ~= nil end

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then finish(0) end
end)
