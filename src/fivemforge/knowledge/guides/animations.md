---
title: Animations and emotes
summary: Find and play an animation, flags, props in the hand, two players, synchronised scenes, walking styles, emote menus
group: people
keywords: animation, emote, dance, TaskPlayAnim, anim dict, ycd, rpemotes, dpemotes, scenario, prop in hand, shared emote, carry, synchronized scene, NetworkCreateSynchronisedScene, walking style, movement clipset, flag 49
runs: yes
---
## Which way

| You want | Do |
|---|---|
| the animation for an action, with code | `fivemforge anim play drink coffee` |
| a person who stands and does something | a scenario: `fivemforge data scenarios smoking`; it brings its own prop |
| an emote menu | `fivemforge new emotes <name>`, or entries for the menu the server has: `anim play dance --as rpemotes` |
| an animation the game does not have | `fivemforge anim make`, from poses in words: `fivemforge guide animation-make` |
| a clip shorter, mirrored, slower, joined, or only for the upper body | `fivemforge anim edit "dictionary:clip" --do "cut 0 1.5; mirror"` |
| sounds that fit an animation | `fivemforge anim timing "dictionary:clip"`: `fivemforge guide animation-make#sounds-in-step` |
| an animation from Blender, Mixamo or a capture | `fivemforge anim convert dance.fbx --dict me@dances_01 --out resources/my_emotes --loop` |
| to know what a .ycd holds | `fivemforge anim info file.ycd`: clips, seconds, flag, pictures |
| several people and props in one exact move | a synchronised scene, below |
| several people, sounds, lines and a camera, one after the other | `fivemforge new roleplay-scene <name>`: `fivemforge guide animation-make#a-scene-on-one-timeline` |

`anim play` puts actions that were measured in the game files first. Everything else comes from the name list: there the clip exists, but only a look tells what it shows.

## Flags

Add the numbers. `anim play` takes `--walk`, `--once`, `--hold` instead.

| Flag | Meaning | | Flag | Meaning |
|---|---|---|---|---|
| 1 | repeat | | 128 | ends when the player moves |
| 2 | stay in the last pose | | 512 | no collision |
| 16 | upper body only | | 1024 | ignores physics |
| 32 | beside other tasks | | 1048576 | hides the weapon |

0 once, 1 loop, 49 loop while walking, 50 hold a pose while walking, 51 both. The blend values are speeds: 8 is almost at once, 1 to 4 soft. A blend of 0 snaps.

## The mistakes behind most reports

- The dictionary was not awaited, or awaited for ever: an unknown name never loads, and `while not HasAnimDictLoaded do Wait(0) end` hangs the script. Ask `DoesAnimDictExist` first and give up after some seconds.
- `RemoveAnimDict` is missing: each dictionary stays in memory.
- The prop stays in the hand after death, a fall or a restart. Watch `IsEntityPlayingAnim` and delete it in `onResourceStop`; the generated code does both.
- `ClearPedTasksImmediately` throws people out of cars. `StopAnimTask` ends one animation, `ClearPedTasks` all softly.
- The player turns around on the spot: the clip moves the root (break-ins, pushing, falling) and is looped on the whole body, flag 1. Take 49, arms only, and turn the ped to the thing first with `TaskTurnPedToFaceCoord`.
- An event that carries dictionary and clip and plays them on any player is a gift for cheaters. Send an id from your own list; the server looks it up.

An animation on the player's own ped is seen by everybody; only the ped's owner may start one. For another player, ask that player's client by event.

## Two players

Both must agree, stand right and start together. `new emotes` does it: request, accept with a key, the server checks distance and consent, one client moves its ped to the measured place. `anim play handshake --as rpemotes` prints the offsets. Measured in the game's own pairs: handshake, hug, kiss and high five 1.17 m apart, face to face; giving something 0.93 m.

## Synchronised scene

One clock for a ped and props, for bank bags, drills, sitting down on an exact spot:

```lua
-- client
local DICT <const>, BAG <const> = 'anim@heists@ornate_bank@thermal_charge', `hei_p_m_bag_var22_arm_s`
local scene, bag

local function await(ready, ms)
    local till = GetGameTimer() + ms
    while not ready() do
        if GetGameTimer() > till then return false end
        Wait(0)
    end
    return true
end

local function stop()
    if scene then NetworkStopSynchronisedScene(scene) end
    if bag then DeleteEntity(bag) end
    scene, bag = nil, nil
    RemoveAnimDict(DICT)
end

---@param at vector3 where the scene stands, usually the coordinates of the door or box
---@param heading number
---@return boolean finished
local function plant(at, heading)
    if scene then return false end
    RequestAnimDict(DICT)
    RequestModel(BAG)
    if not await(function() return HasAnimDictLoaded(DICT) and HasModelLoaded(BAG) end, 5000) then return false end

    local ped = PlayerPedId()
    bag = CreateObject(BAG, at.x, at.y, at.z, true, true, false)
    SetModelAsNoLongerNeeded(BAG)
    scene = NetworkCreateSynchronisedScene(at.x, at.y, at.z, 0.0, 0.0, heading, 2, false, false, 1.0, 0.0, 1.0)
    NetworkAddPedToSynchronisedScene(ped, scene, DICT, 'thermal_charge', 8.0, -8.0, 12, 0, 1000.0, 0) -- 4 keep going + 8 end all when aborted
    NetworkAddEntityToSynchronisedScene(bag, scene, DICT, 'bag_thermal_charge', 8.0, -8.0, 1)
    NetworkStartSynchronisedScene(scene)

    -- A refused scene never gets anywhere, so every wait has an end.
    local id = -1
    await(function() id = NetworkGetLocalSceneFromNetworkId(scene) return id ~= -1 end, 1000)
    local done = id ~= -1 and await(function() return GetSynchronizedScenePhase(id) > 0.99 end, 20000)
    stop()
    return done
end

RegisterCommand('plant', function()
    local ped = PlayerPedId()
    plant(GetEntityCoords(ped), GetEntityHeading(ped))
end, false)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() and scene then stop() end
end)
```

- The server refuses the **whole** scene when it holds a ped or prop another client owns. Let the owner start it, or allow it for that entity on the server with `SetEntityRemoteSyncedScenesAllowed(entity, true)` as long as it is needed.
- With entity lockdown the server creates the props.
- The reward belongs to the server: it counts the time itself and does not believe a "finished" event that comes too early.

## Walking styles

```lua
-- client
local style

local function walk(name)
    local ped = PlayerPedId()
    if style then RemoveClipSet(style) end
    style = nil
    if not name then return ResetPedMovementClipset(ped, 0.5) end
    RequestClipSet(name)
    local till = GetGameTimer() + 3000
    while not HasClipSetLoaded(name) do
        if GetGameTimer() > till then return end
        Wait(0)
    end
    style = name
    SetPedMovementClipset(ped, name, 0.5)
end

RegisterCommand('drunk', function() walk(not style and 'move_m@drunk@a' or nil) end, false)
```

Names: `fivemforge data walk-styles`. A new ped (respawn, clothing menu, model change) walks normally again: set it once more. A walking style of your own needs a clip set file with `CLIP_SETS_FILE` beside the .ycd.

## Emote menus

rpemotes-reborn and dpemotes are GPL-3: do not paste from them into closed scripts, and do not edit them; an update deletes your changes. `fivemforge new emotes my_pack --set format=rpemotes` makes a resource that hands its emotes over through the export `AddEmotes` on client and server; they go away with it. In dpemotes the entries go into `Client/AnimationList.lua`: `anim play sit --as dpemotes` prints them.

Tuning a prop attached to an emote while the person stays connected: `fivemforge guide live-testing` (Tune animation props and particle effects live).
