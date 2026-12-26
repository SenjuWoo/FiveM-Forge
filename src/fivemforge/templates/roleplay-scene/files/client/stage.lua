-- Runs one scene on this client. NPCs, props, sounds and the camera exist only here: every client near runs the same timeline,
-- so nothing has to be kept in step over the network. A player's own animation is seen by the others through the game itself.
-- Several scenes can run near each other: each has its key and its own peds, props, sounds and end.
Stage = {}

local NO_MOVE <const> = { 21, 22, 23, 24, 25, 30, 31, 36, 44, 140, 141, 142, 257, 263 } -- walk, jump, enter, attack, aim, cover

---@class Play
---@field key integer
---@field scene table an entry of Config.Scenes
---@field origin vector4 where the first role stands
---@field cast table<string, integer|false> role -> server id, false: an NPC
---@field mine string? the role of this player
---@field peds table<string, integer>
---@field objects integer[]
---@field loops { id: integer, till: integer }[]
---@field cams integer[]
---@field view integer until when the camera shows, in ms of the game timer
local plays = {} ---@type table<integer, Play>

---@param ready fun(): boolean
---@param till integer
---@return boolean
local function await(ready, till)
    while not ready() do
        if GetGameTimer() > till then return false end
        Wait(0)
    end
    return true
end

---@param origin vector4
---@param offset vector3|vector4
---@return vector3
local function world(origin, offset)
    local turn = math.rad(origin.w)
    local cos, sin = math.cos(turn), math.sin(turn)
    return vector3(origin.x + offset.x * cos - offset.y * sin, origin.y + offset.x * sin + offset.y * cos, origin.z + offset.z)
end

---Loads what the scene needs. What does not come in time is left out: a scene without one prop is better than none.
---@param play Play
---@param till integer
local function load(play, till)
    local dicts, models = {}, {}
    for _, step in ipairs(play.scene.steps) do
        if step.dict then
            if DoesAnimDictExist(step.dict) then dicts[step.dict] = true else print(('^3no animation %s^7'):format(step.dict)) end
        end
        if step.prop then models[step.prop.model] = true end
    end
    for _, role in ipairs(play.scene.roles) do
        if play.cast[role.id] == false then models[role.ped] = true end
    end
    play.dicts, play.models = dicts, models -- noted before the first wait, so that an end in the middle of it gives them back

    for dict in pairs(dicts) do RequestAnimDict(dict) end
    for model in pairs(models) do RequestModel(model) end
    for dict in pairs(dicts) do await(function() return HasAnimDictLoaded(dict) end, till) end
    for model in pairs(models) do await(function() return HasModelLoaded(model) end, till) end
end

---@param play Play
local function enter(play)
    for _, role in ipairs(play.scene.roles) do
        local at = role.at or vector4(0.0, 0.0, 0.0, 0.0)
        local place, heading = world(play.origin, at), (play.origin.w + at.w) % 360.0
        local id, ped = play.cast[role.id], nil
        if role.id == play.mine then
            ped = PlayerPedId()
            SetCurrentPedWeapon(ped, `WEAPON_UNARMED`, true)
        elseif id then
            local player = GetPlayerFromServerId(id)
            ped = player ~= -1 and GetPlayerPed(player) or nil
        elseif HasModelLoaded(role.ped) then
            ped = CreatePed(4, role.ped, place.x, place.y, place.z, heading, false, false)
            SetBlockingOfNonTemporaryEvents(ped, true)
            SetEntityInvincible(ped, true)
        end
        if ped and (role.id == play.mine or not id) then
            SetEntityCoordsNoOffset(ped, place.x, place.y, place.z, false, false, false)
            SetEntityHeading(ped, heading)
        end
        play.peds[role.id] = ped
    end
end

---@param use fun(sounds: table)
local function sounds(use)
    if GetResourceState(Config.Sounds) == 'started' then use(exports[Config.Sounds]) end
end

---@param play Play
---@param name string
---@param ped integer?
---@param seconds number? for a loop
local function sound(play, name, ped, seconds)
    CreateThread(function() -- the first sound of a bank waits until the bank is loaded
        sounds(function(from)
            local id = from:play(name, ped or world(play.origin, vector3(0.0, 0.0, 0.0)))
            if not id or not seconds then return end
            if plays[play.key] == play then play.loops[#play.loops + 1] = { id = id, till = GetGameTimer() + math.floor(seconds * 1000) } else from:stop(id) end
        end)
    end)
end

---@param play Play
---@param now? integer ends the loops whose time is over; without it all of them
local function quiet(play, now)
    for i = #play.loops, 1, -1 do
        local loop = play.loops[i]
        if not now or now >= loop.till then
            sounds(function(from) from:stop(loop.id) end)
            table.remove(play.loops, i)
        end
    end
end

---@param play Play
---@param view table
---@param seconds number
local function camera(play, view, seconds)
    local function cam(pos)
        local at = world(play.origin, pos)
        local id = CreateCamWithParams('DEFAULT_SCRIPTED_CAMERA', at.x, at.y, at.z, 0.0, 0.0, 0.0, view.fov or 50.0, false, 2)
        if type(view.look) == 'string' then
            if play.peds[view.look] then PointCamAtEntity(id, play.peds[view.look], 0.0, 0.0, 0.3, true) end
        else
            local look = world(play.origin, view.look)
            PointCamAtCoord(id, look.x, look.y, look.z)
        end
        play.cams[#play.cams + 1] = id
        return id
    end

    local from = cam(view.pos)
    SetCamActive(from, true)
    RenderScriptCams(true, true, 500, true, false)
    if view.to then SetCamActiveWithInterp(cam(view.to), from, math.floor(seconds * 1000), 1, 1) end
    play.view = GetGameTimer() + math.floor(seconds * 1000)
end

---@param play Play
local function cut(play)
    if #play.cams == 0 then return end
    RenderScriptCams(false, true, 500, true, false)
    for _, id in ipairs(play.cams) do DestroyCam(id, false) end
    play.cams = {}
end

---@param play Play
---@param step table
---@param late number seconds since the moment the step was meant for
local function run(play, step, late)
    local ped = step.who and play.peds[step.who]
    local own = step.who == play.mine or play.cast[step.who] == false
    if ped and step.dict and own and HasAnimDictLoaded(step.dict) then
        local length = GetAnimDuration(step.dict, step.clip)
        local from = late > 0.2 and length > 0.0 and late / length % 1.0 or 0.0
        TaskPlayAnim(ped, step.dict, step.clip, 4.0, 4.0, -1, step.flag or 0, from, false, false, false)
    end
    if ped and step.prop and HasModelLoaded(step.prop.model) then
        local prop, coords = step.prop, GetEntityCoords(ped)
        local at, turn = prop.offset or vector3(0.0, 0.0, 0.0), prop.rotation or vector3(0.0, 0.0, 0.0)
        local object = CreateObjectNoOffset(prop.model, coords.x, coords.y, coords.z, false, false, false)
        SetEntityCollision(object, false, false)
        AttachEntityToEntity(object, ped, GetPedBoneIndex(ped, prop.bone), at.x, at.y, at.z, turn.x, turn.y, turn.z, true, true, false, true, 1, true)
        play.objects[#play.objects + 1] = object
    end
    if step.sound and late < 1.0 then sound(play, step.sound, ped, step.seconds) end
    if step.say then
        BeginTextCommandPrint('STRING')
        AddTextComponentSubstringPlayerName(locale(step.say))
        EndTextCommandPrint(math.floor((step.sound and 3 or step.seconds or 3) * 1000), true)
    end
    if step.camera and play.mine then camera(play, step.camera, step.seconds or 3.0) end
end

---@param kind 'dicts'|'models'
---@param what string|integer
---@return boolean
local function used(kind, what)
    for _, play in pairs(plays) do
        if play[kind] and play[kind][what] then return true end
    end
    return false
end

---@param play Play
local function finish(play)
    if plays[play.key] ~= play then return end

    plays[play.key] = nil
    quiet(play)
    cut(play)
    for _, object in ipairs(play.objects) do DeleteEntity(object) end
    for role, ped in pairs(play.peds) do
        if play.cast[role] == false and DoesEntityExist(ped) then DeleteEntity(ped) end
    end
    if play.mine then ClearPedTasks(PlayerPedId()) end
    for dict in pairs(play.dicts or {}) do
        if not used('dicts', dict) then RemoveAnimDict(dict) end
    end
    for model in pairs(play.models or {}) do
        if not used('models', model) then SetModelAsNoLongerNeeded(model) end
    end
end

---Puts everything of a scene back; without a key, of all of them. No Wait in here: it also runs while the resource stops.
---@param key integer?
function Stage.stop(key)
    if key then
        if plays[key] then finish(plays[key]) end
        return
    end
    for _, play in pairs(plays) do finish(play) end
end

---@param key integer
---@param name string
---@param origin vector4
---@param cast table<string, integer|false>
---@param gone fun() called when this player can no longer take part
---@return boolean mine this player has a role in it
function Stage.play(key, name, origin, cast, gone)
    Stage.stop(key)
    local play = { key = key, scene = Config.Scenes[name], origin = origin, cast = cast, peds = {}, objects = {}, loops = {}, cams = {}, view = 0 }
    for role, id in pairs(cast) do
        if id == GetPlayerServerId(PlayerId()) then play.mine = role end
    end
    plays[key] = play

    CreateThread(function()
        local start = GetGameTimer() + Config.LoadMs
        load(play, start + 3000)
        if plays[key] ~= play then return end
        enter(play)

        local steps, done = play.scene.steps, 0
        while plays[key] == play do
            local now = GetGameTimer()
            local second = (now - start) / 1000
            while steps[done + 1] and steps[done + 1].at <= second do
                done = done + 1
                run(play, steps[done], second - steps[done].at)
            end
            if second >= play.scene.seconds then return finish(play) end

            quiet(play, now)
            if #play.cams > 0 and now >= play.view then cut(play) end
            if play.mine then
                for _, control in ipairs(NO_MOVE) do DisableControlAction(0, control, true) end
                local ped = PlayerPedId()
                if IsPedDeadOrDying(ped, true) or IsPedRagdoll(ped) then
                    gone()
                    return finish(play)
                end
            end
            Wait(0)
        end
    end)
    return play.mine ~= nil
end

---@return string? role of this player
function Stage.role()
    for _, play in pairs(plays) do
        if play.mine then return play.mine end
    end
end

---@return boolean
function Stage.running() return next(plays) ~= nil end
