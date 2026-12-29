-- Asks the questions of config/questions.lua. Which answer is right is told only after the player chose, and the clock is the one of the server.
---@param seed integer
---@return fun(n: integer): integer
local function dice(seed)
    local state = seed
    return function(n)
        state = state * 16807 % 2147483647
        return state % n + 1
    end
end

---@param count integer
---@param roll fun(n: integer): integer
---@return integer[] 1 to count in a new order
local function shuffled(count, roll)
    local list = {}
    for i = 1, count do list[i] = i end
    for i = count, 2, -1 do
        local j = roll(i)
        list[i], list[j] = list[j], list[i]
    end
    return list
end

---@param state table
local function view(state)
    local one = state.questions[state.number]
    state.at = GetGameTimer()
    return { number = state.number, of = #state.questions, text = one.text, answers = one.answers, seconds = Config.AnswerSeconds, score = state.score }
end

Served.quiz = {
    begin = function(seed)
        local roll, questions = dice(seed), {}
        local order = shuffled(#Config.Questions, roll)
        for i = 1, math.min(Config.QuestionsPerRound, #order) do
            local source, answers, right = Config.Questions[order[i]], {}, 1
            for place, original in ipairs(shuffled(#source.answers, roll)) do
                answers[place] = source.answers[original]
                if original == 1 then right = place end -- in the file the first answer is the right one
            end
            questions[i] = { text = source.text, answers = answers, right = right }
        end
        local state = { questions = questions, number = 1, score = 0 }
        return state, view(state)
    end,

    turn = function(state, move)
        local one = state.questions[state.number]
        if not one or type(move) ~= 'table' then return nil end
        if move.act == 'next' then
            if not state.answered then return nil end
            state.answered = false
            state.number = state.number + 1
            return state.questions[state.number] and view(state) or { over = true, score = state.score }
        end
        if state.answered then return nil end

        local left = Config.AnswerSeconds - (GetGameTimer() - state.at) / 1000
        local right = move.answer == one.right and left > -1 -- a second for the way
        local gained = right and 100 + math.floor(100 * math.max(0, left) / Config.AnswerSeconds) or 0
        state.answered, state.score = true, state.score + gained
        return { right = one.right, gained = gained, score = state.score, last = state.number == #state.questions }
    end,
}
