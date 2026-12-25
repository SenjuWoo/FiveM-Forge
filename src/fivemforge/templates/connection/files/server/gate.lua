-- Everything between "Connect" and the loading screen, in one place.
-- A check is fn(player, ui) -> string?: a text refuses the connection, nil lets it go on.
--   ui.say(text)            what the player reads while waiting
--@if rules=yes
--   ui.ask(card) -> table?  shows an Adaptive Card and returns its inputs, nil when nobody answered
--@end
Gate = {}

local RESOURCE <const> = GetCurrentResourceName()
local LIMIT <const> = 15000 -- ms one check may take
--@if rules=yes
local CARD_LIMIT <const> = 120000 -- ms a player may look at one card
--@end
local checks = {} ---@type { name: string, fn: function, untimed: boolean? }[]
local open = {} ---@type table<integer, Connection> by temporary id

---@class Connection
---@field src integer temporary id; the real one comes with playerJoining
---@field name string
---@field ids table<string, string> { license = 'license:...', discord = 'discord:...' }, without the IP address
---@field staff boolean
---@field account integer? set by the check `account`
--@if access=discord
---@field roles table<string, true>? roles on your Discord, set by the check `whitelist`
--@end
---@field deferrals table
---@field over string? why the connection ends before its checks do

---@param name string for the server console
---@param fn fun(player: Connection, ui: GateUi): string?
---@param untimed boolean? true for a check that may take as long as it wants
function Gate.add(name, fn, untimed)
    checks[#checks + 1] = { name = name, fn = fn, untimed = untimed }
end

---@param text string
---@return string text with the place to ask
function Gate.withContact(text)
    return ('%s\n%s'):format(text, locale('contact', Config.Contact))
end

---Ends the connection of an account that is still waiting, for example in the queue.
---@param account integer
---@param text string
function Gate.turnAway(account, text)
    for _, player in pairs(open) do
        if player.account == account then player.over = text end
    end
end

---@param src integer
---@return table<string, string>
function Gate.identifiers(src)
    local ids = {}
    for _, id in ipairs(GetPlayerIdentifiers(src)) do
        local kind = id:match('^(%w+):')
        if kind and kind ~= 'ip' then ids[kind] = id end
    end
    return ids
end

---Runs one check in a thread of its own, so that a query without an answer holds nobody for ever.
---@param check table
---@param player Connection
---@return boolean ok false when the check broke or took too long
---@return string? refusal
local function run(check, player)
--@if rules=yes
    local asking, done = false, nil
--@else
    local done
--@end

    ---@class GateUi
    local ui = {}

    ---@param text string
    function ui.say(text)
        if open[player.src] == player and not done then player.deferrals.update(text) end
    end

--@if rules=yes
    ---@param card table
    ---@return table<string, string>?
    function ui.ask(card)
        if open[player.src] ~= player or done then return nil end
        asking = true

        local answer
        Wait(0) -- a card sent in the same tick as a text can lose against it
        player.deferrals.presentCard(card, function(data) answer = type(data) == 'table' and data or {} end)
        local stop = GetGameTimer() + CARD_LIMIT
        while not answer and GetGameTimer() < stop and not player.over do Wait(200) end

        asking = false
        return answer
    end

--@end
    CreateThread(function() done = table.pack(pcall(check.fn, player, ui)) end)

    local stop = GetGameTimer() + LIMIT
    while not done do
        Wait(50)
        if player.over then return true, player.over end
--@if rules=yes
        if asking or check.untimed then stop = GetGameTimer() + LIMIT end
--@else
        if check.untimed then stop = GetGameTimer() + LIMIT end
--@end
        if not done and GetGameTimer() > stop then done = { false, ('no answer after %d s'):format(LIMIT // 1000) } end
    end
    if not done[1] then print(('^1%s: the check %s failed for %s: %s^7'):format(RESOURCE, check.name, player.name, done[2])) end
    return done[1], done[2]
end

---@param player Connection
---@return string? refusal
local function decide(player)
    for _, check in ipairs(checks) do
        local ok, refusal = run(check, player)
        if not GetPlayerName(player.src) then return nil end -- closed the window; nobody reads the answer

        -- A broken check keeps people out. Staff comes in: somebody has to repair it.
        if not ok then refusal = not player.staff and locale('failed') or nil end
        if refusal then
            print(('%s: %s was refused by the check %s'):format(RESOURCE, player.name, check.name))
            return refusal
        end
    end
end

AddEventHandler('playerConnecting', function(name, _, deferrals)
    local src = source
    deferrals.defer() -- first, before anything can wait or fail

    ---@type Connection
    local player = {
        src = src,
        name = name,
        ids = Gate.identifiers(src),
        staff = IsPlayerAceAllowed(src, RESOURCE .. '.staff'),
        deferrals = deferrals,
    }
    open[src] = player

    -- A player who closes the window disappears without any event.
    CreateThread(function()
        while open[src] == player do
            if not GetPlayerName(src) then player.over = 'left' end
            Wait(500)
        end
    end)

    Wait(0)
    deferrals.update(locale('checking'))
    local ok, refusal = pcall(decide, player)
    if not ok then
        print(('^1%s: %s^7'):format(RESOURCE, refusal))
        refusal = locale('failed')
    end

    if open[src] ~= player then return end -- answered below, this resource stops
    open[src] = nil
    Wait(0)
    if refusal then return deferrals.done(refusal) end
    deferrals.done() -- never done(nil): one nil argument is a refusal with the text "Unknown error"
end)

-- Whoever waits while this resource stops would wait for ever.
AddEventHandler('onResourceStop', function(resource)
    if resource ~= RESOURCE then return end
    for src, player in pairs(open) do
        open[src] = nil
        player.deferrals.done(locale('restarting'))
    end
end)
