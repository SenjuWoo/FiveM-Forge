-- What a puzzle looks like follows from a number, the seed: the page draws it, the server draws it again and looks at the answers.
-- The page gets what it needs to draw it, never the answer.
Puzzles = {}

---The next numbers of a seed.
---@param seed integer
---@return fun(n: integer): integer next from 0 to n - 1
local function dice(seed)
    local state = seed
    return function(n)
        state = state * 16807 % 2147483647
        return state % n
    end
end

---@param list any[]
---@param next fun(n: integer): integer
local function shuffle(list, next)
    for i = #list, 2, -1 do
        local j = next(i) + 1
        list[i], list[j] = list[j], list[i]
    end
    return list
end

---@param game string
---@param level integer
---@param seed integer
---@return table puzzle
function Puzzles.make(game, level, seed)
    local next = dice(seed)
    if game == 'timing' then
        local rounds = {}
        for i = 1, 2 + (level + 1) // 2 do rounds[i] = 90 + next(200) end
        return { rounds = rounds, width = 62 - level * 8, speed = 150 + level * 45 }
    elseif game == 'pins' then
        local pins = {}
        for i = 1, 2 + level do pins[i] = 12 + next(77) end
        return { pins = pins, room = 9 - level, picks = level > 3 and 2 or 3 }
    elseif game == 'code' then
        local code = shuffle({ 0, 1, 2, 3, 4, 5, 6, 7, 8, 9 }, next)
        local length = level > 3 and 5 or 4
        return { length = length, tries = 10 - level, code = table.concat(code, '', 1, length) }
    elseif game == 'wires' then
        local order = {}
        for i = 1, 3 + (level + 1) // 2 + (level > 2 and 1 or 0) do order[i] = i end
        return { order = shuffle(order, next) }
    elseif game == 'sequence' then
        local steps, before = {}, -1
        for i = 1, 3 + level do
            local pad = next(9)
            if pad == before then pad = (pad + 1) % 9 end -- the same lamp twice looks like one
            steps[i], before = pad, pad
        end
        return { steps = steps, pace = 620 - level * 60 }
    end
    error(('there is no puzzle %s'):format(game), 2)
end

---How many digits are right and in their place, and how many are only right.
---@param code string
---@param guess string
---@return integer place
---@return integer digit
function Puzzles.compare(code, guess)
    local place, digit = 0, 0
    for i = 1, #code do
        local at = code:find(guess:sub(i, i), 1, true)
        if at == i then place = place + 1 elseif at then digit = digit + 1 end
    end
    return place, digit
end

---@param game string
---@param puzzle table
---@param answer any what the page says the player did
---@return boolean right
---@return integer least the shortest time in milliseconds a person needs for it
function Puzzles.check(game, puzzle, answer)
    if type(answer) ~= 'table' then return false, 0 end
    local function numbers(count)
        if #answer ~= count then return false end
        for i = 1, count do
            if type(answer[i]) ~= 'number' or answer[i] ~= answer[i] or math.abs(answer[i]) > 1e6 then return false end
        end
        return true
    end

    if game == 'timing' then
        if not numbers(#puzzle.rounds) then return false, 0 end
        for i, start in ipairs(puzzle.rounds) do
            local angle = answer[i] * puzzle.speed / 1000 % 360
            if angle < start - 4 or angle > start + puzzle.width + 4 then return false, 0 end
        end
        return true, #puzzle.rounds * 300
    elseif game == 'pins' then
        if not numbers(#puzzle.pins) then return false, 0 end
        for i, place in ipairs(puzzle.pins) do
            if math.abs(answer[i] - place) > puzzle.room + 0.5 then return false, 0 end
        end
        return true, #puzzle.pins * 400
    elseif game == 'wires' then
        if not numbers(#puzzle.order) then return false, 0 end
        for i, right in ipairs(puzzle.order) do
            if answer[i] ~= right then return false, 0 end
        end
        return true, #puzzle.order * 200
    elseif game == 'sequence' then
        if not numbers(#puzzle.steps) then return false, 0 end
        for i, pad in ipairs(puzzle.steps) do
            if answer[i] ~= pad then return false, 0 end
        end
        return true, #puzzle.steps * (puzzle.pace + 80)
    end
    return false, 0 -- a code is decided guess by guess
end
