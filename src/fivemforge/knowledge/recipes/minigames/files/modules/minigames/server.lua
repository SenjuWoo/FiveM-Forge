-- Eight games for locks, hacks and puzzles. The server makes the puzzle, waits, and checks the solution itself.
--   if Minigame.play(src, 'wires', 2) then ... end      name, level 1 (easy) to 5; it waits and returns true or false
-- One game per player. No answer, a wrong one, one that no person can give so fast, or leaving counts as lost.
Minigame = {}

local random = math.random

---@param n integer
---@return integer[] the numbers 1 to n in any order
local function shuffled(n)
    local list = {}
    for i = 1, n do list[i] = i end
    for i = n, 2, -1 do
        local j = random(i)
        list[i], list[j] = list[j], list[i]
    end
    return list
end

---@param value any
---@param low number
---@param high number
---@return boolean
local function between(value, low, high) return type(value) == 'number' and value >= low and value <= high end

---@param list any
---@param count integer
---@return boolean
local function hasLength(list, count) return type(list) == 'table' and #list == count end

---@class Game
---@field make fun(level: integer): table, table? what the page gets; what only the server knows
---@field seconds fun(level: integer): integer time for the player
---@field least fun(puzzle: table): integer ms a person needs at the very least
---@field check fun(answer: any, puzzle: table, secret: table?, taken: integer): boolean

---@type table<string, Game>
local GAMES = {}

-- Each pin opens near one angle; the page sends the angle at which it was turned.
GAMES.lockpick = {
    make = function(level)
        local pins = {}
        for i = 1, 1 + (level + 1) // 2 do pins[i] = random(10, 170) end
        return { pins = pins, width = 16 - level * 2, strength = 6 - level // 2 }
    end,
    seconds = function(level) return 40 + level * 5 end,
    least = function(puzzle) return #puzzle.pins * 600 end,
    check = function(answer, puzzle)
        if not hasLength(answer, #puzzle.pins) then return false end
        for i, at in ipairs(puzzle.pins) do
            if not between(answer[i], at - puzzle.width / 2 - 1, at + puzzle.width / 2 + 1) then return false end
        end
        return true
    end,
}

-- right[answer[i]] has to be the wire of left[i].
GAMES.wires = {
    make = function(level) return { left = shuffled(3 + level), right = shuffled(3 + level) } end,
    seconds = function(level) return 26 - level * 2 end,
    least = function(puzzle) return #puzzle.left * 250 end,
    check = function(answer, puzzle)
        if not hasLength(answer, #puzzle.left) then return false end
        for i, wire in ipairs(puzzle.left) do
            if puzzle.right[answer[i]] ~= wire then return false end
        end
        return true
    end,
}

-- The digits never leave the server; every guess is asked here.
GAMES.code = {
    make = function(level)
        local digits = {}
        for i = 1, 4 do digits[i] = random(6) end
        return { tries = 11 - level }, { digits = digits, used = 0, found = false }
    end,
    seconds = function() return 120 end,
    least = function() return 500 end,
    check = function(_, _, secret) return secret ~= nil and secret.found end,
}

GAMES.memory = {
    make = function(level)
        local order = {}
        for i = 1, 3 + level do
            repeat order[i] = random(9) until order[i] ~= order[i - 1]
        end
        return { order = order, ms = 650 - level * 60 }
    end,
    seconds = function(level) return 20 + level * 4 end,
    least = function(puzzle) return #puzzle.order * puzzle.ms end,
    check = function(answer, puzzle)
        if not hasLength(answer, #puzzle.order) then return false end
        for i, tile in ipairs(puzzle.order) do
            if answer[i] ~= tile then return false end
        end
        return true
    end,
}

---Where the marker is after so many ms: 0 to 1 and back.
---@param ms number
---@param period integer
---@return number
local function sweep(ms, period)
    local at = ms % (period * 2) / period
    return at <= 1 and at or 2 - at
end

-- The page sends the moment of each press; the server knows where the marker was then.
GAMES.timing = {
    make = function(level)
        local fields = {}
        local width = 0.24 - level * 0.03
        for i = 1, 1 + level do fields[i] = { from = random(15, 95 - math.ceil(width * 100)) / 100, width = width } end
        return { fields = fields, period = 1500 - level * 160 }
    end,
    seconds = function(level) return 14 + level * 4 end,
    least = function(puzzle) return #puzzle.fields * 200 end,
    check = function(answer, puzzle, _, taken)
        if not hasLength(answer, #puzzle.fields) then return false end
        local before = 0
        for i, field in ipairs(puzzle.fields) do
            local ms = answer[i]
            if not between(ms, before, taken + 500) then return false end
            local at = sweep(ms, puzzle.period)
            if at < field.from - 0.02 or at > field.from + field.width + 0.02 then return false end
            before = ms
        end
        return true
    end,
}

-- The page sends the moment each arrow was pressed, 0 for a missed one.
GAMES.rhythm = {
    make = function(level)
        local notes, at = {}, 1800
        for i = 1, 8 + level * 3 do
            notes[i] = { at = at, lane = random(4) }
            at = at + random(2) * (460 - level * 45)
        end
        return { notes = notes, window = 190 - level * 12, need = math.ceil(#notes * 0.75) }
    end,
    seconds = function() return 30 end,
    least = function(puzzle) return puzzle.notes[#puzzle.notes].at - 300 end,
    check = function(answer, puzzle)
        if not hasLength(answer, #puzzle.notes) then return false end
        local hits = 0
        for i, note in ipairs(puzzle.notes) do
            if between(answer[i], note.at - puzzle.window - 5, note.at + puzzle.window + 5) then hits = hits + 1 end
        end
        return hits >= puzzle.need
    end,
}

GAMES.safe = {
    make = function(level)
        local numbers, last = {}, 0
        for i = 1, 2 + (level + 1) // 2 do
            repeat numbers[i] = random(0, 39) until math.abs(numbers[i] - last) > 4
            last = numbers[i]
        end
        return { numbers = numbers }
    end,
    seconds = function(level) return 60 - level * 5 end,
    least = function(puzzle) return #puzzle.numbers * 500 end,
    check = function(answer, puzzle)
        if not hasLength(answer, #puzzle.numbers) then return false end
        for i, number in ipairs(puzzle.numbers) do
            if answer[i] ~= number then return false end
        end
        return true
    end,
}

---Moves the tile at `cell` into the gap when it lies beside it. Cells are 1 to 9, the gap is tile 9.
---@param board integer[]
---@param cell integer
---@return boolean
local function slide(board, cell)
    for gap = 1, 9 do
        if board[gap] == 9 then
            local rows, columns = math.abs((gap - 1) // 3 - (cell - 1) // 3), math.abs((gap - 1) % 3 - (cell - 1) % 3)
            if rows + columns ~= 1 then return false end
            board[gap], board[cell] = board[cell], 9
            return true
        end
    end
    return false
end

---@param board integer[]
---@return boolean
local function inOrder(board)
    for i = 1, 9 do
        if board[i] ~= i then return false end
    end
    return true
end

-- Mixed by moves, so it can always be solved; the page sends the moves, and they are made here once more.
GAMES.slide = {
    make = function(level)
        local board, last = { 1, 2, 3, 4, 5, 6, 7, 8, 9 }, 0
        local moves = 0
        while moves < 4 + level * 6 or inOrder(board) do
            local cell = random(9)
            if board[cell] ~= last then
                local tile = board[cell]
                if slide(board, cell) then last, moves = tile, moves + 1 end
            end
        end
        return { board = board }
    end,
    seconds = function(level) return 60 + level * 20 end,
    least = function() return 800 end,
    check = function(answer, puzzle)
        if type(answer) ~= 'table' or #answer > 600 then return false end
        local board = table.clone(puzzle.board)
        for _, cell in ipairs(answer) do
            if math.type(cell) ~= 'integer' or cell < 1 or cell > 9 or not slide(board, cell) then return false end
        end
        return inOrder(board)
    end,
}

GAMES.hack = GAMES.code -- the name the recipe minigame uses

local running = {} ---@type table<integer, { id: integer, game: Game, puzzle: table, secret: table?, began: integer, won: boolean? }>
local count = 0

---@param src integer
---@param name string
---@param level integer? 1 (default) to 5
---@return boolean won
function Minigame.play(src, name, level)
    local game = GAMES[name] or error(('there is no minigame %q'):format(tostring(name)), 2)
    if running[src] or not GetPlayerName(src) then return false end

    level = math.max(1, math.min(5, level or 1))
    count = count + 1
    local puzzle, secret = game.make(level)
    local mine = { id = count, game = game, puzzle = puzzle, secret = secret, began = GetGameTimer() }
    running[src] = mine
    local seconds = game.seconds(level)
    TriggerClientEvent('{{name}}:game', src, mine.id, name == 'hack' and 'code' or name, puzzle, seconds)
    local ends = mine.began + seconds * 1000 + 3000 -- the page shows the result for a moment
    while mine.won == nil and running[src] == mine and GetGameTimer() < ends do Wait(50) end

    if running[src] == mine then
        running[src] = nil
        if mine.won == nil then TriggerClientEvent('{{name}}:gameOver', src) end
    end
    return mine.won == true
end

RegisterNetEvent('{{name}}:gameDone', function(id, answer)
    local mine = running[source]
    if not mine or mine.id ~= id or mine.won ~= nil then return end
    local taken = GetGameTimer() - mine.began
    mine.won = answer ~= nil and taken >= mine.game.least(mine.puzzle) and mine.game.check(answer, mine.puzzle, mine.secret, taken) == true
end)

lib.callback.register('{{name}}:gameGuess', function(src, id, guess)
    local mine = running[src]
    local secret = mine and mine.id == id and mine.secret
    if not secret or secret.found or secret.used >= mine.puzzle.tries or not hasLength(guess, 4) then return nil end

    local rest, right, near = { 0, 0, 0, 0, 0, 0 }, 0, 0
    for i, digit in ipairs(secret.digits) do
        if not between(guess[i], 1, 6) or math.type(guess[i]) ~= 'integer' then return nil end
        if guess[i] == digit then right = right + 1 else rest[digit] = rest[digit] + 1 end
    end
    for i, digit in ipairs(secret.digits) do
        if guess[i] ~= digit and rest[guess[i]] > 0 then
            near = near + 1
            rest[guess[i]] = rest[guess[i]] - 1
        end
    end
    secret.used, secret.found = secret.used + 1, right == 4
    return { right = right, near = near, left = mine.puzzle.tries - secret.used }
end)

AddEventHandler('playerDropped', function() running[source] = nil end)
