-- A skill check started by the server: Minigame.play(src, 'lockpick') waits and returns true or false.
-- One game per player, answers for another game or faster than a person are refused, no answer counts as lost.
Minigame = {}

---@type table<string, { stages: string[], keys: string[] }> stages for lib.skillCheck: 'easy', 'medium' or 'hard'
local GAMES <const> = {
    lockpick = { stages = { 'easy', 'easy', 'medium' }, keys = { 'w', 'a', 's', 'd' } },
    hack = { stages = { 'medium', 'medium', 'hard' }, keys = { '1', '2', '3', '4' } },
}
-- The recipe minigames has a page of its own for each of these; here they are skill checks too, so scripts work with both.
for _, name in ipairs({ 'wires', 'code', 'memory', 'timing', 'rhythm', 'safe', 'slide' }) do GAMES[name] = GAMES.hack end
local LEAST <const> = 250 -- ms a person needs for one stage at the very least
local LIMIT <const> = 30000 -- ms after which the game is lost

local running = {} ---@type table<integer, { id: integer, began: integer, least: integer, result: promise }>
local count = 0

---@param src integer
---@param won boolean
local function finish(src, won)
    local game = running[src]
    running[src] = nil
    game.result:resolve(won)
end

---@param src integer
---@param name string an entry of GAMES
---@return boolean won
function Minigame.play(src, name)
    local kind = GAMES[name] or error(('there is no minigame %q'):format(name), 2)
    if running[src] or not GetPlayerName(src) then return false end

    count = count + 1
    local game = { id = count, began = GetGameTimer(), least = #kind.stages * LEAST, result = promise.new() }
    running[src] = game
    TriggerClientEvent('{{name}}:minigame', src, game.id, kind.stages, kind.keys)
    SetTimeout(LIMIT, function()
        if running[src] ~= game then return end
        TriggerClientEvent('{{name}}:minigameCancel', src)
        finish(src, false)
    end)
    return Citizen.Await(game.result)
end

RegisterNetEvent('{{name}}:minigameResult', function(id, won)
    local src = source
    local game = running[src]
    if not game or id ~= game.id then return end
    finish(src, won == true and GetGameTimer() - game.began >= game.least)
end)

AddEventHandler('playerDropped', function()
    if running[source] then finish(source, false) end
end)
