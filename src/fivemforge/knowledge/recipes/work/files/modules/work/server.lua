-- Work that takes time: the client shows it, the server decides whether it was done.
--   if Work.run(src, { seconds = 5, label = 'Searching', coords = place, scenario = 'PROP_HUMAN_BUM_BIN' }) then ... end
-- It waits. False: given up, walked away, dead, or an answer that came too early. One work at a time for each player.
Work = {}

---@class WorkOptions
---@field seconds number
---@field label string what the progress circle says
---@field coords vector3? the player has to be here at the end; default: where he stands now
---@field distance number? metres, default 3
---@field anim { dict: string, clip: string, flag: integer? }?
---@field scenario string?
---@field prop { model: string, bone: integer?, pos: vector3, rot: vector3 }?
---@field game string|{ [1]: string, level: integer? }? a game of the module minigame that has to be won afterwards
---@field still boolean? false: the player may walk while he works

local PATIENCE <const> = 10000 -- ms after which an answer is no longer waited for

local working = {} ---@type table<integer, { token: integer, done: boolean? }>
local count = 0

---@param src integer
---@return boolean
function Work.busy(src) return working[src] ~= nil end

---@param src integer
---@param options WorkOptions
---@return boolean done
function Work.run(src, options)
    local ped = GetPlayerPed(src)
    if working[src] or ped == 0 or GetEntityHealth(ped) <= 0 then return false end

    count = count + 1
    local mine = { token = count }
    working[src] = mine
    local place, bucket = options.coords or GetEntityCoords(ped), GetPlayerRoutingBucket(src)
    local least = math.floor(options.seconds * 1000)
    local ends = GetGameTimer() + least
    TriggerClientEvent('{{name}}:work', src, mine.token, {
        ms = least, label = options.label, anim = options.anim, scenario = options.scenario, prop = options.prop, still = options.still ~= false,
    })
    while mine.done == nil and working[src] == mine and GetGameTimer() < ends + PATIENCE do Wait(50) end

    local done = mine.done == true and working[src] == mine and GetGameTimer() >= ends
        and Guard.near(src, place, options.distance or 3.0, bucket) and GetEntityHealth(GetPlayerPed(src)) > 0
    if done and options.game then
        local game = type(options.game) == 'table' and options.game or { options.game }
        done = Minigame ~= nil and Minigame.play(src, game[1], game.level) and Guard.near(src, place, options.distance or 3.0, bucket)
    end
    if working[src] == mine then working[src] = nil end
    return done
end

RegisterNetEvent('{{name}}:workDone', function(token, done)
    local mine = working[source]
    if mine and mine.token == token and mine.done == nil then mine.done = done == true end
end)

AddEventHandler('playerDropped', function() working[source] = nil end)
