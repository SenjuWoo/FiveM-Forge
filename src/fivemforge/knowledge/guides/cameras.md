---
title: Cameras and scenes
summary: Scripted cameras, moving shots, previews for creators and garages, far away places, cutscenes, getting back safely
group: code
keywords: cam, camera, scripted camera, cutscene, preview, orbit, character creator, cctv, security camera, intro, fov, depth of field, fade, raycast
runs: yes
---
## There and back

One function that always restores everything, called from every way out: the button, death, an error, the resource stopping. A forgotten one leaves the player with a frozen view until they reconnect.

```lua
-- client
local cam

local function closeCam(ease)
    if not cam then return end
    RenderScriptCams(false, ease and ease > 0 or false, ease or 0, true, false)
    DestroyCam(cam, false)
    cam = nil
    ClearFocus()
    ClearTimecycleModifier()
    DisplayRadar(true)
    FreezeEntityPosition(PlayerPedId(), false)
end

local function openCam(coords, target, fov, ease)
    closeCam()
    cam = CreateCamWithParams('DEFAULT_SCRIPTED_CAMERA', coords.x, coords.y, coords.z, 0.0, 0.0, 0.0, fov or 50.0, false, 2)
    PointCamAtCoord(cam, target.x, target.y, target.z)
    SetCamActive(cam, true)
    RenderScriptCams(true, ease and ease > 0 or false, ease or 0, true, false)
    DisplayRadar(false)
    FreezeEntityPosition(PlayerPedId(), true)
end

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then closeCam() end
end)

exports('openCam', openCam)
exports('closeCam', closeCam)
```

Players can still walk and shoot behind a scripted camera. Freeze them as above, or `DisableAllControlActions(0)` each frame and give back single keys with `EnableControlAction`.

## A moving shot

Two cameras; the game moves from one to the other.

```lua
-- client
local function sweep(from, to, target, ms)
    local a = CreateCamWithParams('DEFAULT_SCRIPTED_CAMERA', from.x, from.y, from.z, 0.0, 0.0, 0.0, 50.0, false, 2)
    local b = CreateCamWithParams('DEFAULT_SCRIPTED_CAMERA', to.x, to.y, to.z, 0.0, 0.0, 0.0, 35.0, false, 2)
    PointCamAtCoord(a, target.x, target.y, target.z)
    PointCamAtCoord(b, target.x, target.y, target.z)
    SetCamActive(a, true)
    RenderScriptCams(true, false, 0, true, false)
    SetCamActiveWithInterp(b, a, ms, 1, 1)
    Wait(ms)
    RenderScriptCams(false, true, 800, true, false)
    DestroyCam(a, false)
    DestroyCam(b, false)
end

exports('sweep', sweep)
```

## A place far away

The game loads the world around the player, not around the camera. A camera 500 m away shows a low detail world without interiors unless the focus moves too.

```lua
-- client
local function showPlace(coords)
    SetFocusPosAndVel(coords.x, coords.y, coords.z, 0.0, 0.0, 0.0)
    NewLoadSceneStartSphere(coords.x, coords.y, coords.z, 60.0, 0)  -- before the fade: streaming starts with the move
    DoScreenFadeOut(300)
    while not IsScreenFadedOut() do Wait(0) end
    local stop = GetGameTimer() + 5000
    while not IsNewLoadSceneLoaded() and GetGameTimer() < stop do Wait(50) end
    NewLoadSceneStop()
    DoScreenFadeIn(500)
end

exports('showPlace', showPlace)
```

- Start the scene load before the fade or camera dive; always stop it with `NewLoadSceneStop()` when the wait ends and in `onResourceStop`.
- `ClearFocus()` on the way back.
- Other players and networked cars there: on Legacy the server also looks around a player's free camera (`GetPlayerFocusPos(src)` on the server shows what it uses), so a security camera usually shows live people. Read in the server source, not seen in a game: test it with two players.
- Every fade out needs its fade in on every path, also after an error: a black screen is the most reported bug of spawn scripts.

## Turning around a ped or car

The page sends mouse movement (`fivemforge guide ui`); the script keeps an angle and a distance.

```lua
-- client
local orbit

local function place()
    local base = GetEntityCoords(orbit.entity)
    local rad = math.rad(orbit.angle)
    SetCamCoord(orbit.cam, base.x + math.cos(rad) * orbit.distance, base.y + math.sin(rad) * orbit.distance, base.z + orbit.height)
    PointCamAtCoord(orbit.cam, base.x, base.y, base.z + orbit.look)
end

local function startOrbit(entity)
    orbit = { entity = entity, angle = GetEntityHeading(entity) + 90.0, distance = 2.2, height = 0.6, look = 0.3 }
    orbit.cam = CreateCam('DEFAULT_SCRIPTED_CAMERA', true)
    SetCamFov(orbit.cam, 40.0)
    place()
    RenderScriptCams(true, true, 500, true, false)
end

RegisterNUICallback('orbit', function(data, cb)
    if orbit then
        orbit.angle = (orbit.angle + (tonumber(data.dx) or 0) * 0.4) % 360
        orbit.distance = math.min(4.0, math.max(0.6, orbit.distance + (tonumber(data.zoom) or 0) * 0.1))
        place()
    end
    cb({})
end)

exports('startOrbit', startOrbit)
```

Close-ups, as values to start from: face `look 0.65, distance 0.8`, torso `0.3, 1.3`, shoes `-0.8, 1.2`. Heads move with idle animations; `PointCamAtPedBone(cam, ped, 31086, 0.0, 0.0, 0.0, true)` follows the head.

## What is in front of the camera

```lua
-- client
local function lookingAt(range)
    local from, normal = GetWorldCoordFromScreenCoord(0.5, 0.5)
    local to = from + normal * (range or 10.0)
    local ray = StartShapeTestLosProbe(from.x, from.y, from.z, to.x, to.y, to.z, 511, PlayerPedId(), 4)
    local status, hit, coords, _, entity
    repeat
        Wait(0)
        status, hit, coords, _, entity = GetShapeTestResult(ray)
    until status ~= 1
    if status == 2 and (hit == 1 or hit == true) then return coords, entity end
end

exports('lookingAt', lookingAt)
```

The result is ready a frame or more later: the values mean nothing while the status is 1. `entity` can be a wall's number that is no entity: `DoesEntityExist` and `GetEntityType` before using it.

## Details

- Rotation order is 2 wherever a native asks. Rotation is pitch, roll, yaw in degrees.
- Blurred background: `SetCamUseShallowDofMode(cam, true)`, `SetCamNearDof`, `SetCamFarDof`, `SetCamDofStrength(cam, 1.0)` once, and `SetUseHiDof()` every frame.
- Hand-held feel: `ShakeCam(cam, 'HAND_SHAKE', 0.3)`; stop with `StopCamShaking(cam, true)`.
- Colour: `SetTimecycleModifier('name')`, names in `fivemforge data timecycles`.
- Several shots or one of the game's cutscenes, with skip, loading behind black and one tested way out: `fivemforge recipe scene --into <resource>`.
- Original cutscenes, in the order the game's own scripts use: `RequestCutscene(name, 8)`; wait for `CanRequestAssetsForCutsceneEntity()`, then `SetCutsceneEntityStreamingFlags('MP_1', 0, 1)`; wait for `HasCutsceneLoaded()`, then `RegisterEntityForCutscene(ped, 'MP_1', 0, 0, 0)` and `StartCutscene(4)`; end on `HasCutsceneFinished()`, never on a fixed `Wait`. Every wait needs a limit. It plays for one client; other players see that ped stand still.
- Test what the player sees at 21:9 and 4:3 as well; a framing that fits 16:9 cuts heads at 4:3.
