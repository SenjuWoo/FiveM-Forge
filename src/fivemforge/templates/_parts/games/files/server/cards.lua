-- Twenty-one against the house, ten hands. The cards lie here: a client learns a card when it lies on the table, never before.
local HANDS <const> = 10
local START <const> = 100
local BETS <const> = { [10] = true, [25] = true, [50] = true }

---Four packs, shuffled. The same seed gives the same cards: both players of a duel get them.
---@param seed integer
---@return integer[] cards from 0 to 51: rank = card % 13 (0 is the ace), suit = card // 13
local function shoe(seed)
    local cards, state = {}, seed
    for i = 1, 208 do cards[i] = (i - 1) % 52 end
    for i = 208, 2, -1 do
        state = state * 16807 % 2147483647
        local j = state % i + 1
        cards[i], cards[j] = cards[j], cards[i]
    end
    return cards
end

---@param cards integer[]
---@return integer
local function worth(cards)
    local sum, aces = 0, 0
    for _, card in ipairs(cards) do
        local rank = card % 13
        sum = sum + (rank == 0 and 11 or math.min(rank + 1, 10))
        if rank == 0 then aces = aces + 1 end
    end
    while sum > 21 and aces > 0 do sum, aces = sum - 10, aces - 1 end
    return sum
end

---@param state table
local function view(state)
    local open = state.phase ~= 'play'
    return {
        phase = state.phase, hand = state.hand, hands = HANDS, chips = state.score, bet = state.bet, result = state.result, won = state.won,
        player = state.player, worth = worth(state.player), house = open and state.house or { state.house[1] }, houseWorth = open and worth(state.house) or nil,
    }
end

local function draw(state) return table.remove(state.cards) end

---The house draws to seventeen, then the bet is paid. The bet was taken when it was placed.
local function settle(state)
    local me = worth(state.player)
    local natural = me == 21 and #state.player == 2
    if me <= 21 and not (natural and worth(state.house) ~= 21) then
        while worth(state.house) < 17 do state.house[#state.house + 1] = draw(state) end
    end
    local house = worth(state.house)
    local back, result
    if me > 21 then back, result = 0, 'bust'
    elseif natural and house ~= 21 then back, result = state.bet * 5 // 2, 'natural'
    elseif house > 21 or me > house then back, result = state.bet * 2, 'won'
    elseif me == house then back, result = state.bet, 'draw'
    else back, result = 0, 'lost' end
    state.score, state.won, state.result = state.score + back, back - state.bet, result
    state.phase = (state.hand >= HANDS or state.score < 10) and 'over' or 'done'
end

Served.cards = {
    begin = function(seed)
        local state = { cards = shoe(seed), score = START, hand = 1, bet = 0, phase = 'bet', player = {}, house = {} }
        return state, view(state)
    end,

    turn = function(state, move)
        if type(move) ~= 'table' then return nil end
        if state.phase == 'done' and move.act == 'next' then
            state.phase, state.hand, state.bet, state.player, state.house, state.result, state.won = 'bet', state.hand + 1, 0, {}, {}, nil, nil
        elseif state.phase == 'bet' and BETS[move.bet] and move.bet <= state.score then
            state.bet, state.score, state.phase = move.bet, state.score - move.bet, 'play'
            state.player, state.house = { draw(state), draw(state) }, { draw(state), draw(state) }
            if worth(state.player) == 21 then settle(state) end
        elseif state.phase == 'play' and move.act == 'hit' then
            state.player[#state.player + 1] = draw(state)
            if worth(state.player) >= 21 then settle(state) end
        elseif state.phase == 'play' and move.act == 'stand' then
            settle(state)
        elseif state.phase == 'play' and move.act == 'double' and #state.player == 2 and state.score >= state.bet then
            state.score, state.bet = state.score - state.bet, state.bet * 2
            state.player[3] = draw(state)
            settle(state)
        else
            return nil
        end
        return view(state)
    end,
}
