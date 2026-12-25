-- Compares every two seconds what the server sees of each player with what can be true, and writes down what cannot.
-- Other scripts hear of it on the server:
--   AddEventHandler('{{name}}:suspect', function(src, what, detail) end)      what: teleport, speed, health, godmode, weapon

local KICK_AFTER <const> = 0 -- reports of one kind until the player is removed; 0 never removes anybody. Read the log for some days first
local EVERY <const> = 2000 -- ms
local QUIET <const> = 60000 -- ms until the same thing is reported again for a player
local SPAWNING <const> = 120000 -- ms after a player joins or a character loads in which it may be moved

local JUMP <const> = 400.0 -- metres between two looks; no vehicle is that fast
local RUN <const> = 15.0 -- metres per second on foot
local HEALTH <const> = 200
local ARMOUR <const> = 100
local WEAPONS <const> = { -- nobody gets these on this server
    [`WEAPON_RAILGUN`] = 'railgun',
    [`WEAPON_MINIGUN`] = 'minigun',
    [`WEAPON_RPG`] = 'rocket launcher',
    [`WEAPON_GRENADELAUNCHER`] = 'grenade launcher',
    [`WEAPON_HOMINGLAUNCHER`] = 'homing launcher',
}

local LOOKS <const> = { teleport = 1, speed = 3, health = 2, godmode = 5, weapon = 2 } -- in a row, before it is reported
local EXCUSES <const> = { -- the kinds of the recipe `exempt` that explain it, and the time after joining
    teleport = { 'teleport', 'noclip', 'spawning' },
    speed = { 'teleport', 'noclip', 'vehicle' },
    health = { 'health', 'model' },
    godmode = { 'health', 'noclip', 'spawning' },
    weapon = { 'weapon' },
}

---@class Watched
---@field place { coords: vector3, bucket: integer, onFoot: boolean, alive: boolean, at: integer }?
---@field streak table<string, integer> looks in a row
---@field quiet table<string, integer> not reported again before this time
---@field reports table<string, integer>
---@field excused table<string, integer> kind of exemption -> its end

local players = {} ---@type table<integer, Watched>

---@param src integer
---@return Watched
local function watched(src)
    players[src] = players[src] or { streak = {}, quiet = {}, reports = {}, excused = {} }
    return players[src]
end

---What cannot be true about this ped right now.
---@return table<string, string> found kind -> detail
local function look(src, ped, before, now)
    local found = {}
    if before and before.bucket == now.bucket and before.alive and now.alive then
        local far, seconds = #(now.coords.xy - before.coords.xy), (now.at - before.at) / 1000
        if far > JUMP then
            found.teleport = ('%.0f metres in %.1f seconds'):format(far, seconds)
        elseif before.onFoot and now.onFoot and far / seconds > RUN then
            found.speed = ('%.0f metres per second on foot'):format(far / seconds)
        end
    end

    local health, armour = GetEntityHealth(ped), GetPedArmour(ped)
    if health > HEALTH or armour > ARMOUR then found.health = ('health %d, armour %d'):format(health, armour) end
    if GetPlayerInvincible(src) then found.godmode = 'the player cannot be hurt' end
    local weapon = WEAPONS[GetSelectedPedWeapon(ped)]
    if weapon then found.weapon = weapon end
    return found
end

---@param state Watched
---@param what string
---@param at integer
---@return boolean
local function isExcused(state, what, at)
    for _, kind in ipairs(EXCUSES[what]) do
        if (state.excused[kind] or 0) >= at then return true end
    end
    return false
end

---@param src integer
---@param state Watched
---@param what string
---@param detail string
---@param at integer
local function report(src, state, what, detail, at)
    if at < (state.quiet[what] or 0) then return end
    state.quiet[what] = at + QUIET
    state.reports[what] = (state.reports[what] or 0) + 1

    print(('[suspect] %s (%d) %s: %s'):format(GetPlayerName(src), src, what, detail))
    TriggerEvent('{{name}}:suspect', src, what, detail)
    if KICK_AFTER > 0 and state.reports[what] >= KICK_AFTER then DropPlayer(src, 'The server saw something that cannot be. Please ask the team.') end
end

---@param src integer
local function inspect(src)
    local ped = GetPlayerPed(src)
    if ped == 0 then return end

    local state, at = watched(src), GetGameTimer()
    local now = {
        coords = GetEntityCoords(ped),
        bucket = GetPlayerRoutingBucket(src),
        onFoot = GetVehiclePedIsIn(ped, false) == 0,
        alive = GetEntityHealth(ped) > 0,
        at = at,
    }
    local found = look(src, ped, state.place, now)
    state.place = now
    for what, looks in pairs(LOOKS) do
        local detail = not isExcused(state, what, at) and found[what]
        state.streak[what] = detail and (state.streak[what] or 0) + 1 or 0
        if detail and state.streak[what] >= looks then report(src, state, what, detail, at) end
    end
end

CreateThread(function()
    while true do
        Wait(EVERY)
        for _, src in ipairs(GetPlayers()) do inspect(tonumber(src)) end
    end
end)

-- One more look after the end belongs to the exemption: the change may show only then.
AddEventHandler('{{name}}:exempt', function(src, what, on, ms)
    if on then watched(src).excused[what] = GetGameTimer() + ms + EVERY end
end)

-- Who joins is moved to the character screen, where nothing hurts, then to the place of the last visit or the one picked in a menu.
local function spawning(src) watched(src).excused.spawning = GetGameTimer() + SPAWNING end

AddEventHandler('playerJoining', function() spawning(source) end)
for _, event in ipairs({ 'esx:playerLoaded', 'QBCore:Server:PlayerLoaded', 'ox:playerLoaded' }) do
    AddEventHandler(event, function(player) spawning(type(player) == 'table' and player.PlayerData.source or player) end)
end

AddEventHandler('playerDropped', function() players[source] = nil end)
