-- Every check between "Connect" and the loading screen, in one place.
-- A check is fn(player, ui) -> string? : a text refuses the connection, nil lets it go on.
--   player = { src, name, licence, ids }        ids = { license = 'license:...', discord = 'discord:...' }
--   ui.say(text)                                what the player reads while it waits
--   ui.ask(card) -> table?                      shows an Adaptive Card, returns its inputs; nil when nobody answered
Gate = {}

local RESOURCE <const> = GetCurrentResourceName()
local LIMIT <const> = 60000 -- ms all checks together may take; time in front of a card does not count
local CARD_LIMIT <const> = 120000 -- ms a player may look at one card
local FAILED <const> = 'The server could not check your connection. Try again in a minute.'
local checks = {} ---@type { name: string, fn: function }[]

---@param name string for the server console
---@param fn fun(player: GatePlayer, ui: GateUi): string?
function Gate.add(name, fn)
    checks[#checks + 1] = { name = name, fn = fn }
end

---@param src integer
---@param name string
---@param deferrals table
local function connecting(src, name, deferrals)
    local ids = {}
    for _, id in ipairs(GetPlayerIdentifiers(src)) do
        local kind = id:match('^(%w+):')
        if kind and kind ~= 'ip' then ids[kind] = id end
    end

    local left, open = false, true
    local spent, since = 0, GetGameTimer() ---@type integer, integer? since is nil while a card is open

    -- A player who closes the window disappears without playerDropped.
    local function gone()
        left = left or not GetPlayerName(src)
        return left
    end

    ---@class GatePlayer
    local player = { src = src, name = name, ids = ids, licence = ids.license2 or ids.license }

    ---@class GateUi
    local ui = {}

    ---@param text string
    function ui.say(text)
        if open and not gone() then deferrals.update(text) end
    end

    ---@param card table
    ---@return table<string, string>?
    function ui.ask(card)
        if not open or gone() then return nil end
        spent, since = spent + GetGameTimer() - since, nil

        local answer
        Wait(0) -- a card sent in the same tick as a text can lose against it
        deferrals.presentCard(card, function(data) answer = type(data) == 'table' and data or {} end)
        local stop = GetGameTimer() + CARD_LIMIT
        while not answer and GetGameTimer() < stop and not gone() do Wait(200) end

        since = GetGameTimer()
        return not left and answer or nil
    end

    local result = promise.new()
    CreateThread(function()
        for _, check in ipairs(checks) do
            local ok, refusal = pcall(check.fn, player, ui)
            if not ok then
                print(('^1%s: the check %s failed: %s^7'):format(RESOURCE, check.name, refusal))
                refusal = FAILED -- a broken check keeps people out, it does not let them in
            end
            if refusal or left then return result:resolve(refusal or '') end
        end
        result:resolve(false)
    end)
    CreateThread(function() -- a query that never answers must not hold the player for ever
        while open do
            Wait(500)
            if gone() then return result:resolve('') end
            if spent + (since and GetGameTimer() - since or 0) > LIMIT then
                print(('^3%s: %s waited %d s for the checks^7'):format(RESOURCE, name, LIMIT // 1000))
                return result:resolve('The server is busy. Try again in a minute.')
            end
        end
    end)

    local refusal = Citizen.Await(result)
    open = false
    Wait(0)
    if left then return end
    if refusal then return deferrals.done(refusal) end
    deferrals.done() -- never done(nil): one nil argument is a refusal with the text "Unknown error"
end

AddEventHandler('playerConnecting', function(name, _, deferrals)
    local src = source -- a temporary id above 65535; playerJoining(oldId) brings the real one
    deferrals.defer() -- first, before anything can wait or fail
    Wait(0)

    local ok, problem = pcall(connecting, src, name, deferrals)
    if not ok then
        print(('^1%s: %s^7'):format(RESOURCE, problem))
        deferrals.done(FAILED)
    end
end)
