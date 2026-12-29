-- Games on a page and the lists of the best players.
--   Arcade.play(src, 'snake')        snake, blocks or lanes
--   Arcade.versus(src, other)        four in a row; every move is made here
Arcade = {}

local config <const> = Config.Arcade
local MOST <const> = { snake = 25, blocks = 40, lanes = 25 } -- points a second nobody reaches for long

local running = {} ---@type table<integer, { id: integer, game: string, began: integer, over: boolean? }>
local lists = {} ---@type table<string, { who: string|integer, name: string, score: integer }[]>
local count = 0

---@param src integer
---@param text string
local function tell(src, text) TriggerClientEvent('ox_lib:notify', src, { description = text, type = 'inform' }) end

---@param src integer
---@return string
local function nameOf(src) return Framework.charName(src) or ('ID %d'):format(src) end

---@param game string
local function best(game)
    lists[game] = lists[game] or json.decode(GetResourceKvpString('arcade:' .. game) or '[]')
    return lists[game]
end

---@param src integer
---@param game string
---@param score integer
---@return integer? place in the list, nil when it is not good enough
local function enter(src, game, score)
    local list, who = best(game), Framework.charId(src)
    if not who or score < 1 then return nil end
    for i, row in ipairs(list) do
        if row.who == who then
            if row.score >= score then return i end
            table.remove(list, i)
            break
        end
    end
    local place = #list + 1
    for i, row in ipairs(list) do
        if score > row.score then
            place = i
            break
        end
    end
    if place > config.keep then return nil end
    table.insert(list, place, { who = who, name = nameOf(src), score = score })
    list[config.keep + 1] = nil
    SetResourceKvp('arcade:' .. game, json.encode(list))
    return place
end

---@param src integer
---@param game string
---@return integer? id nil when the player may not play
local function begin(src, game)
    if not MOST[game] or not Can.check(src, config.needs) then return nil end
    count = count + 1
    running[src] = { id = count, game = game, began = GetGameTimer() }
    return count
end

---@param src integer
---@param game string
function Arcade.play(src, game)
    local id = begin(src, game)
    if id then TriggerClientEvent('{{name}}:arcade', src, id, game) end
end

lib.callback.register('{{name}}:arcadeAgain', function(src)
    local mine = running[src]
    if not mine or not Guard.allow(src, 'arcade', 1, 3) then return nil end
    return begin(src, mine.game)
end)

lib.callback.register('{{name}}:arcadeDone', function(src, id, score)
    local mine = running[src]
    if not mine or mine.id ~= id or mine.over then return nil end
    mine.over = true
    local seconds = (GetGameTimer() - mine.began) / 1000
    score = Guard.int(score, 0, math.floor(MOST[mine.game] * seconds) + 100)
    if not score then return nil end
    local place = enter(src, mine.game, score)
    if score > 0 then Activity.done(src, 'arcade') end
    local rows = {}
    for i, row in ipairs(best(mine.game)) do rows[i] = { name = row.name, score = row.score } end
    return { place = place, best = rows }
end)

-- Four in a row: 7 columns, 6 rows, cell = (column - 1) * 6 + row, row 1 at the bottom; 0 is empty.
local playing = {} ---@type table<integer, table> player = the match
local WAYS <const> = { { 1, 0 }, { 0, 1 }, { 1, 1 }, { 1, -1 } }

---@param board integer[]
---@param side integer
---@return integer[]? cells the four that win
local function four(board, side)
    for column = 1, 7 do
        for row = 1, 6 do
            for _, way in ipairs(WAYS) do
                local cells = {}
                for i = 0, 3 do
                    local c, r = column + way[1] * i, row + way[2] * i
                    if c > 7 or r < 1 or r > 6 or board[(c - 1) * 6 + r] ~= side then break end
                    cells[i + 1] = (c - 1) * 6 + r
                end
                if #cells == 4 then return cells end
            end
        end
    end
end

local function show(match)
    for side, player in ipairs(match.people) do
        TriggerClientEvent('{{name}}:four', player, {
            id = match.id, board = match.board, turn = match.turn, side = side, names = match.names, seconds = config.seconds,
            over = match.over, winner = match.winner, cells = match.cells,
        })
    end
end

---@param match table
---@param winner integer? 1 or 2, nil when nobody won
local function finish(match, winner)
    if match.over then return end
    match.over, match.winner = true, winner
    for side, player in ipairs(match.people) do
        if playing[player] == match then playing[player] = nil end
        if side == winner then Activity.done(player, 'arcade') end
    end
    show(match)
end

---Gives the turn to `side`; whoever waits too long has lost.
---@param match table
---@param side integer
local function turn(match, side)
    match.turn, match.moves = side, match.moves + 1
    local move = match.moves
    SetTimeout(config.seconds * 1000 + 1000, function()
        if match.moves == move then finish(match, 3 - side) end
    end)
    show(match)
end

---@param src integer begins
---@param other integer
---@return boolean
function Arcade.versus(src, other)
    if src == other or playing[src] or playing[other] or not GetPlayerName(src) or not GetPlayerName(other) then return false end
    count = count + 1
    local match = { id = count, people = { src, other }, names = { nameOf(src), nameOf(other) }, board = {}, moves = 0 }
    for i = 1, 42 do match.board[i] = 0 end
    playing[src], playing[other] = match, match
    turn(match, 1)
    return true
end

RegisterNetEvent('{{name}}:fourDrop', function(id, column)
    local src = source
    local match = playing[src]
    column = Guard.int(column, 1, 7)
    if not match or match.id ~= id or not column or match.people[match.turn] ~= src then return end
    for cell = (column - 1) * 6 + 1, column * 6 do
        if match.board[cell] == 0 then
            local side = match.turn
            match.board[cell] = side
            match.cells = four(match.board, side)
            if match.cells then return finish(match, side) end
            if match.moves >= 42 then return finish(match) end
            return turn(match, 3 - side)
        end
    end
end)

---@param src integer
local function giveUp(src)
    local match = playing[src]
    if match then finish(match, match.people[1] == src and 2 or 1) end
end

RegisterNetEvent('{{name}}:fourLeave', function(id)
    if playing[source] and playing[source].id == id then giveUp(source) end
end)

AddEventHandler('playerDropped', function()
    giveUp(source)
    running[source] = nil
end)

-- The window: games, the best players, and whom to play against.

---@param src integer
---@return integer[]
local function near(src)
    local found, at = {}, GetEntityCoords(GetPlayerPed(src))
    for _, player in ipairs(GetPlayers()) do
        local other = tonumber(player) --[[@as integer]]
        if other ~= src and Framework.charId(other) and not playing[other] and Guard.near(other, at, config.distance, GetPlayerRoutingBucket(src)) then found[#found + 1] = other end
    end
    return found
end

---@param src integer
---@param tab string
---@return MenuData
local function window(src, tab)
    local rows = {}
    for _, game in ipairs(config.games) do
        local list = MOST[game] and best(game) or {}
        if tab == 'play' then
            rows[#rows + 1] = { id = game, title = locale('arcade_' .. game), text = locale(('arcade_%s_how'):format(game)), plate = list[1] and tostring(list[1].score) or nil, button = locale('arcade_play') }
        elseif MOST[game] then
            local names = {}
            for i, row in ipairs(list) do names[i] = ('%d. %s %d'):format(i, row.name, row.score) end
            rows[#rows + 1] = { title = locale('arcade_' .. game), text = #names > 0 and table.concat(names, '   ') or locale('arcade_nobody'), button = false }
        end
    end
    return { title = locale('arcade_title'), rows = rows, tab = tab, tabs = { { id = 'play', label = locale('arcade_games') }, { id = 'best', label = locale('arcade_best') } } }
end

---@param src integer
---@param other integer
local function ask(src, other)
    Menu.show(other, {
        title = locale('arcade_four'), text = locale('arcade_question', nameOf(src)),
        rows = { { id = 'yes', button = locale('arcade_yes'), tone = 'go' }, { id = 'no', button = locale('arcade_no') } },
    }, function(_, answer)
        if answer ~= 'yes' or not GetPlayerName(src) or not Arcade.versus(src, other) then tell(src, locale('arcade_refused', nameOf(other))) end
        return nil
    end)
end

---@param src integer
---@return MenuData
local function opponents(src)
    local rows = {}
    for i, other in ipairs(near(src)) do rows[i] = { id = ('with:%d'):format(other), title = nameOf(other), button = locale('arcade_ask') } end
    return { title = locale('arcade_four'), text = locale('arcade_four_how'), rows = rows, empty = locale('arcade_alone') }
end

---@param src integer
local function openWindow(src)
    local ok, why = Can.check(src, config.needs)
    if not ok then return tell(src, why --[[@as string]]) end
    Menu.show(src, window(src, 'play'), function(_, picked)
        if picked == 'play' or picked == 'best' then return window(src, picked) end
        if picked == 'four' then return opponents(src) end
        local other = tonumber(tostring(picked):match('^with:(%d+)$')) --[[@as integer?]]
        if not other then
            Menu.close(src)
            Arcade.play(src, picked --[[@as string]])
            return nil
        end
        for _, player in ipairs(near(src)) do
            if player == other and Guard.allow(other, 'arcadeAsked', 0.1, 3) then
                ask(src, other)
                return nil, locale('arcade_asked', nameOf(other)), true
            end
        end
        return opponents(src)
    end)
end

if config.command then
    RegisterCommand(config.command, function(src)
        if src ~= 0 and Framework.charId(src) then openWindow(src) end
    end, false)
end

RegisterNetEvent('{{name}}:arcadeMachine', function(index)
    local src = source
    local place = type(index) == 'number' and config.machines[index]
    if place and Guard.allow(src, 'arcade', 1, 3) and Guard.near(src, place, 3.0) then openWindow(src) end
end)

Activity.offer('arcade')
