-- Plays the sounds of animations at their moments. Every client looks at the peds near it and reads how far their animation
-- has come: the sounds stay right when it repeats, starts late or is seen by somebody who just arrived, and nothing goes
-- over the network.
--   Cues.add('dictionary', 'clip', { { at = 0.45, name = 'clap' }, { name = 'typing' } })
-- at is a share of the clip, from 0 to 1. Without at the sound is a loop and runs for as long as the animation.
Cues = {}

local SOUNDS <const> = '{{sounds}}' -- the resource with the sounds, made by fivemforge audio sounds
local RANGE <const> = 30.0 -- metres
local LOOK_MS <const> = 250 -- how often new animations are looked for; what began in between is caught up with

---@class Clip
---@field dict string
---@field name string
---@field cues { at: number?, name: string }[]
---@field peds table<integer, { last: number, loops: integer[], over: boolean? }> who plays it right now

local clips = {} ---@type Clip[]
local running = false
local warned = false

---@param use fun(sounds: table)
local function sounds(use)
    if GetResourceState(SOUNDS) == 'started' then
        use(exports[SOUNDS])
    elseif not warned then
        warned = true
        print(('^3the resource %s with the sounds is not started^7'):format(SOUNDS))
    end
end

---In a thread of its own: the first sound of a bank waits until the bank is loaded.
---@param cue { name: string }
---@param ped integer
local function play(cue, ped)
    CreateThread(function()
        sounds(function(from) from:play(cue.name, ped) end)
    end)
end

---@param clip Clip
---@param ped integer
local function begin(clip, ped)
    local phase, length = GetEntityAnimCurrentTime(ped, clip.dict, clip.name), GetEntityAnimTotalTime(ped, clip.dict, clip.name)
    local since = length > 0.0 and (LOOK_MS + 100) / length or 0.0
    local state = { last = phase > since and phase - since or -1.0, loops = {} }
    clip.peds[ped] = state

    for _, cue in ipairs(clip.cues) do
        if not cue.at then
            CreateThread(function()
                sounds(function(from)
                    local id = from:play(cue.name, ped)
                    if id and state.over then from:stop(id) elseif id then state.loops[#state.loops + 1] = id end
                end)
            end)
        end
    end
end

---@param clip Clip
---@param ped integer
local function finish(clip, ped)
    local was = clip.peds[ped]
    clip.peds[ped] = nil
    was.over = true
    if #was.loops > 0 then
        sounds(function(from)
            for _, id in ipairs(was.loops) do from:stop(id) end
        end)
    end
end

---@param clip Clip
---@param ped integer
---@param from number
---@param to number
local function between(clip, ped, from, to)
    for _, cue in ipairs(clip.cues) do
        if cue.at and cue.at > from and cue.at <= to then play(cue, ped) end
    end
end

---@param clip Clip
---@param ped integer
---@param state { last: number }
local function follow(clip, ped, state)
    local phase = GetEntityAnimCurrentTime(ped, clip.dict, clip.name)
    if phase < state.last - 0.02 then -- it started again; from its second half that is the next round of a loop
        if state.last > 0.5 then between(clip, ped, state.last, 1.0) end
        state.last = -1.0
    end
    if phase > state.last then
        between(clip, ped, state.last, phase)
        state.last = phase
    end
end

local function look()
    local here = GetEntityCoords(PlayerPedId())
    for _, ped in ipairs(GetGamePool('CPed')) do
        if #(GetEntityCoords(ped) - here) < RANGE then
            for _, clip in ipairs(clips) do
                if not clip.peds[ped] and IsEntityPlayingAnim(ped, clip.dict, clip.name, 3) then begin(clip, ped) end
            end
        end
    end
end

---@return boolean busy somebody near plays one of the clips
local function step()
    local busy = false
    for _, clip in ipairs(clips) do
        for ped, state in pairs(clip.peds) do
            if DoesEntityExist(ped) and IsEntityPlayingAnim(ped, clip.dict, clip.name, 3) then
                follow(clip, ped, state)
                busy = true
            else
                finish(clip, ped)
            end
        end
    end
    return busy
end

local function run()
    local due = 0
    while true do
        if GetGameTimer() >= due then
            due = GetGameTimer() + LOOK_MS
            look()
        end
        Wait(step() and 0 or LOOK_MS)
    end
end

---@param dict string
---@param name string the clip
---@param cues { at: number?, name: string }[] the line from fivemforge anim timing or anim make; it takes the place of an earlier one
function Cues.add(dict, name, cues)
    for _, clip in ipairs(clips) do
        if clip.dict == dict and clip.name == name then
            clip.cues = cues
            return
        end
    end
    clips[#clips + 1] = { dict = dict, name = name, cues = cues, peds = {} }
    if not running then
        running = true
        CreateThread(run)
    end
end

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for _, clip in ipairs(clips) do
        for ped in pairs(clip.peds) do finish(clip, ped) end
    end
end)
