-- Begins every round, keeps the time, and decides what counts. A client that plays sends its score as a wish: the server believes it once,
-- and only as many points as the time allows. Games with a file of their own in server/ are decided here move by move.
Served = {} ---@type table<string, { begin: (fun(seed: integer): table, table), turn: (fun(state: table, move: any): table?) }>

---@class Round
---@field id integer
---@field game string
---@field seed integer
---@field at integer
---@field state table? of a game the server decides
---@field duel table?

Games = { actions = {} } ---@type { actions: table<string, fun(src: integer, data: table): table>, nameOf: fun(src: integer): string }

local rounds = {} ---@type table<integer, Round>
local lasts = {} ---@type table<integer, { game: string, seed: integer, score: integer }> the last finished round, to challenge somebody with
local boards = {} ---@type table<string, { license: string, name: string, score: integer }[]> the best of every player, sorted
local duels = json.decode(GetResourceKvpString('duels') or '[]') ---@type table[]
local counter = 0

for id in pairs(Config.Games) do
    boards[id] = json.decode(GetResourceKvpString('board:' .. id) or '[]')
end

---@param src integer
---@return string?
local function license(src) return GetPlayerIdentifierByType(src, 'license') end

---@param src integer
---@return string
function Games.nameOf(src)
--@if framework=standalone
    return GetPlayerName(src)
--@else
    return Framework.charName(src) or GetPlayerName(src)
--@end
end

---@param game string
---@param me string license
---@return integer best
---@return integer? rank
local function mine(game, me)
    for rank, row in ipairs(boards[game]) do
        if row.license == me then return row.score, rank end
    end
    return 0, nil
end

---@param game string
---@param me string
---@return table[] the ten best, and the player's own line when it is further down
local function top(game, me)
    local rows = {}
    for rank, row in ipairs(boards[game]) do
        if rank <= 10 or row.license == me then rows[#rows + 1] = { rank = rank, name = row.name, score = row.score, me = row.license == me } end
    end
    return rows
end

---@param game string
---@param src integer
---@param score integer
---@return boolean record the best this player ever had
local function enter(game, src, score)
    local me, board = license(src), boards[game] ---@cast me string
    local best = mine(game, me)
    if score <= best then return false end
    for i, row in ipairs(board) do
        if row.license == me then table.remove(board, i) break end
    end
    local at = 1
    while board[at] and board[at].score >= score do at = at + 1 end
    table.insert(board, at, { license = me, name = Games.nameOf(src), score = score })
    while #board > Config.Kept do board[#board] = nil end
    SetResourceKvp('board:' .. game, json.encode(board))
    return true
end

local function saveDuels()
    while #duels > 200 do table.remove(duels, 1) end
    SetResourceKvp('duels', json.encode(duels))
end

---@param wanted string license
---@return integer?
local function online(wanted)
    for _, id in ipairs(GetPlayers()) do
        local src = tonumber(id) ---@cast src integer
        if license(src) == wanted then return src end
    end
end

---Tells the challenger how it went.
---@param duel table
---@param score integer
local function settle(duel, score)
    for i, other in ipairs(duels) do
        if other == duel then table.remove(duels, i) break end
    end
    saveDuels()
    local src = online(duel.from)
    if src then TriggerClientEvent('{{name}}:duel', src, { game = duel.game, name = duel.toName, score = score, mine = duel.score }) end
    TriggerEvent('{{name}}:decided', duel, score) -- for your other server scripts: bets, a league
end

---Ends the round of a player with this score.
---@param src integer
---@param round Round
---@param score integer
---@return table
local function finish(src, round, score)
    rounds[src] = nil
    local me = license(src) ---@cast me string
    local record = enter(round.game, src, score)
    lasts[src] = { game = round.game, seed = round.seed, score = score }
    local best, rank = mine(round.game, me)
    local answer = { score = score, record = record, best = best, rank = rank, board = top(round.game, me) }
    if round.duel then
        answer.duel = { name = round.duel.fromName, score = round.duel.score }
        settle(round.duel, score)
    end
    TriggerEvent('{{name}}:finished', src, round.game, score, record) -- for your other server scripts: prizes, tickets
    return answer
end

local ACTIONS = Games.actions

---Everything the first view shows.
function ACTIONS.home(src, data)
    local game = Config.Games[data.game] and data.game or Config.First
    local me, open = license(src), {}
    if not me then return { problem = 'no_answer' } end
    for _, duel in ipairs(duels) do
        if duel.to == me and Config.Games[duel.game] then open[#open + 1] = { id = duel.id, game = duel.game, name = duel.fromName, score = duel.score } end
    end
    local best, rank = mine(game, me)
    return { game = game, best = best, rank = rank, board = top(game, me), duels = open }
end

function ACTIONS.begin(src, data)
    local game, duel = data.game, nil
    if data.duel then
        for _, one in ipairs(duels) do
            if one.id == data.duel and one.to == license(src) and not one.begun then duel, game = one, one.game end
        end
        if not duel then return { problem = 'duel_gone' } end
    end
    if type(game) ~= 'string' or not Config.Games[game] then return { problem = 'no_answer' } end
--@if place=cabinet

    if Cabinets.game(src) ~= game then return { problem = 'too_far' } end
--@if framework!=standalone
    if Config.Price > 0 and not Framework.removeMoney(src, Config.Account, Config.Price, '{{name}}') then return { problem = 'no_money' } end
--@end
--@end

    if rounds[src] and rounds[src].duel then settle(rounds[src].duel, 0) end -- walked away from a duel
    counter = counter + 1
    local round = { id = counter, game = game, seed = duel and duel.seed or math.random(1, 2147483646), at = GetGameTimer(), duel = duel }
    if duel then duel.begun = true end -- one try, as the challenger had
    rounds[src] = round
    local answer = { round = round.id, seed = round.seed, duel = duel and { name = duel.fromName, score = duel.score } }
    if Served[game] then
        round.state, answer.first = Served[game].begin(round.seed)
        answer.seed = 0 -- what will be dealt or asked stays here
    end
    return answer
end

---A move in a game the server decides.
function ACTIONS.turn(src, data)
    local round = rounds[src]
    if not round or round.id ~= data.round or not round.state then return { problem = 'no_round' } end
    return Served[round.game].turn(round.state, data.move) or { problem = 'not_now' }
end

function ACTIONS.finish(src, data)
    local round = rounds[src]
    if not round or round.id ~= data.round then return { problem = 'no_round' } end
    if round.state then return finish(src, round, round.state.score) end

    local limit, seconds = Config.Games[round.game], (GetGameTimer() - round.at) / 1000
    local score = Guard.int(data.score, 0, 1000000000)
    if not score or score > limit.head + limit.perSecond * seconds then
        print(('^3%s (%d) sent %s points in %s after %d s: not counted^7'):format(GetPlayerName(src), src, tostring(data.score), round.game, math.floor(seconds)))
        if round.duel then settle(round.duel, 0) end
        rounds[src] = nil
        return { problem = 'not_counted' }
    end
    return finish(src, round, score)
end

---Who can be challenged.
function ACTIONS.players(src)
    local list = {}
    for _, id in ipairs(GetPlayers()) do
        local other = tonumber(id) ---@cast other integer
        if other ~= src then list[#list + 1] = { id = other, name = Games.nameOf(other) } end
    end
    table.sort(list, function(a, b) return a.name:lower() < b.name:lower() end)
    return { players = list }
end

---The other one plays the same round and has to beat the score.
function ACTIONS.challenge(src, data)
    local last, target = lasts[src], Guard.int(data.target, 1, 65535)
    if not last or not target or target == src or not GetPlayerName(target) then return { problem = 'nobody' } end
    local from, to = license(src), license(target)
    for _, duel in ipairs(duels) do
        if duel.from == from and duel.to == to and duel.game == last.game then return { problem = 'duel_open' } end
    end
    counter = counter + 1
    duels[#duels + 1] = {
        id = os.time() * 1000 + counter % 1000, game = last.game, seed = last.seed, score = last.score,
        from = from, fromName = Games.nameOf(src), to = to, toName = Games.nameOf(target),
    }
    saveDuels()
    TriggerClientEvent('{{name}}:challenged', target, { game = last.game, name = Games.nameOf(src), score = last.score })
    return { ok = true, name = Games.nameOf(target) }
end

RegisterNetEvent('{{name}}:ask', function(id, what, data)
    local src = source
    if math.type(id) ~= 'integer' or type(what) ~= 'string' or not ACTIONS[what] then return end
    if not Guard.allow(src, 'ask', 4, 12) then return TriggerClientEvent('{{name}}:answer', src, id, { problem = 'slow_down' }) end
    TriggerClientEvent('{{name}}:answer', src, id, ACTIONS[what](src, type(data) == 'table' and data or {}))
end)

AddEventHandler('playerDropped', function()
    local round = rounds[source]
    if round and round.duel then settle(round.duel, 0) end
    rounds[source], lasts[source] = nil, nil
end)

---exports['{{name}}']:board('snake') gives { { name, score }, ... }, the best first
exports('board', function(game)
    local rows = {}
    for i, row in ipairs(boards[game] or {}) do rows[i] = { name = row.name, score = row.score } end
    return rows
end)

---Empties a list of records: exports['{{name}}']:clear('snake')
exports('clear', function(game)
    if not boards[game] then return end
    boards[game] = {}
    DeleteResourceKvp('board:' .. game)
end)
