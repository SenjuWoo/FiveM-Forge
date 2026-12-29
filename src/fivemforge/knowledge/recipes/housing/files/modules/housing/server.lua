-- Who owns which home, who has a key, and who is inside right now. Every home is a private copy of the world.
--   Homes.owner('davis')      id of the character, or nil
--   Homes.inside(src)         id of the home a player is in, or nil
Homes = {}

local config <const> = Config.Housing
local SAVED <const> = 'home:'
local REACH <const> = 3.5
local LOOK_MS <const> = 5000

---@class Home
---@field owner string
---@field name string
---@field keys table<string, string> character = name

local homes = {} ---@type table<string, table> places of the config by id
local owned = {} ---@type table<string, Home?>
local inside = {} ---@type table<integer, string>
local arrived = {} ---@type table<integer, boolean> seen in there; the way in takes a moment
local busy = {} ---@type table<string, true>

for _, home in ipairs(config.homes) do
    homes[home.id] = home
    owned[home.id] = json.decode(GetResourceKvpString(SAVED .. home.id) or 'null') or nil
end

---@param id string
---@return string?
function Homes.owner(id) return owned[id] and owned[id].owner end

---@param src integer
---@return string?
function Homes.inside(src) return inside[src] end

---@param id string
local function save(id)
    if owned[id] then SetResourceKvp(SAVED .. id, json.encode(owned[id])) else DeleteResourceKvp(SAVED .. id) end
end

---@param src integer
---@param text string
---@param kind string
local function tell(src, text, kind) TriggerClientEvent('ox_lib:notify', src, { description = text, type = kind }) end

---@param src integer
---@return string
local function nameOf(src) return Framework.charName(src) or ('ID %d'):format(src) end

---The homes a player may open: a blip for each, and nothing about the others.
---@param src integer
local function mine(src)
    local list, me = {}, Framework.charId(src)
    for id, home in pairs(owned) do
        if me and (home.owner == me or home.keys[me]) then list[#list + 1] = id end
    end
    TriggerClientEvent('{{name}}:homes', src, list)
end

---@param src integer
---@param id string
---@return boolean
local function hasKey(src, id)
    local home, me = owned[id], Framework.charId(src)
    return home ~= nil and me ~= nil and (home.owner == me or home.keys[me] ~= nil)
end

---Gives the copy of the world back when nobody is in it any more.
---@param id string
local function clear(id)
    for _, other in pairs(inside) do
        if other == id then return end
    end
    Buckets.free('home:' .. id)
end

local watching = false

---A hospital, an admin or a jail may take somebody out of the home: he must not stay in its copy of the world, alone.
local function watch()
    if watching then return end
    watching = true
    CreateThread(function()
        while next(inside) do
            Wait(LOOK_MS)
            for src, id in pairs(table.clone(inside)) do
                local door = config.insides[homes[id].inside].door
                if #(GetEntityCoords(GetPlayerPed(src)) - door.xyz) < 100.0 then
                    arrived[src] = true
                elseif arrived[src] then
                    inside[src] = nil
                    if GetPlayerRoutingBucket(src) == Buckets.of('home:' .. id) then SetPlayerRoutingBucket(src, 0) end
                    clear(id)
                end
            end
        end
        watching = false
    end)
end

---@param src integer
---@param id string
local function enter(src, id)
    local at = config.insides[homes[id].inside].door
    inside[src], arrived[src] = id, nil
    watch()
    SetPlayerRoutingBucket(src, Buckets.take('home:' .. id))
    TriggerClientEvent('{{name}}:homeMove', src, at, homes[id].inside)
end

---@param src integer
local function leave(src)
    local id = inside[src]
    if not id then return end
    inside[src] = nil
    SetPlayerRoutingBucket(src, 0)
    local door = homes[id].door
    TriggerClientEvent('{{name}}:homeMove', src, vector4(door.x, door.y, door.z, 0.0), false)
    clear(id)
end

---@param src integer
---@param id string
local function buy(src, id)
    if owned[id] or busy[id] then return locale('home_owned') end
    local me, count = Framework.charId(src) --[[@as string]], 0
    for _, home in pairs(owned) do
        if home.owner == me then count = count + 1 end
    end
    if count >= config.most then return locale('home_most') end
    local ok, why = Can.check(src, config.needs)
    if not ok then return why end
    busy[id] = true -- a second buyer waits outside while the money is taken
    ok, why = Reward.take(src, { bank = homes[id].price }, 'home ' .. id)
    if ok then
        owned[id] = { owner = me, name = nameOf(src), keys = {} }
        save(id)
    end
    busy[id] = nil
    if not ok then return why end
    mine(src)
    return locale('home_bought'), true
end

---@param src integer
---@param id string
local function sell(src, id)
    local home = owned[id]
    if not home or home.owner ~= Framework.charId(src) then return end
    owned[id] = nil
    save(id)
    Reward.give(src, { bank = homes[id].price * config.back // 100 }, 'home ' .. id)
    for player, at in pairs(table.clone(inside)) do
        if at == id then leave(player) end
    end
    for _, player in ipairs(GetPlayers()) do mine(tonumber(player) --[[@as integer]]) end
    return locale('home_sold'), true
end

---@param src integer
---@param id string
local function ring(src, id)
    for player, at in pairs(inside) do
        if at == id and hasKey(player, id) then
            Menu.show(player, { title = homes[id].label, text = locale('home_rings', nameOf(src)), rows = { { id = 'in', button = locale('home_let_in'), tone = 'go' } } }, function(_, picked)
                if picked == 'in' and inside[player] == id and Guard.near(src, homes[id].door, REACH + 5.0) then enter(src, id) end
                return nil
            end)
            return
        end
    end
    return locale('home_nobody')
end

---@param src integer
---@param id string
---@return table
local function window(src, id)
    local place, home, rows = homes[id], owned[id], {}
    if not home then
        rows[1] = { id = 'buy', title = locale('home_free'), plate = ('$%d'):format(place.price), button = locale('home_buy'), tone = 'go' }
        return { title = place.label, rows = rows }
    end
    if hasKey(src, id) then rows[1] = { id = 'enter', button = locale('home_enter'), tone = 'go' } else rows[1] = { id = 'ring', button = locale('home_ring') } end
    if home.owner == Framework.charId(src) then
        for _, player in ipairs(GetPlayers()) do
            local other = tonumber(player) --[[@as integer]]
            if other ~= src and Framework.charId(other) and not hasKey(other, id) and Guard.near(other, place.door, 8.0) then
                rows[#rows + 1] = { id = ('give:%d'):format(other), title = locale('home_give', nameOf(other)), button = locale('home_keys') }
            end
        end
        for who, name in pairs(home.keys) do rows[#rows + 1] = { id = 'take:' .. who, title = locale('home_take', name), button = locale('home_keys'), tone = 'stop' } end
        rows[#rows + 1] = { id = 'sell', title = locale('home_sell'), text = locale('home_sell_text', place.price * config.back // 100), button = locale('home_sell'), tone = 'stop' }
    end
    return { title = place.label, text = locale(home.owner == Framework.charId(src) and 'home_yours' or 'home_owned'), rows = rows }
end

---@param src integer
---@param id string
---@param picked string
local function act(src, id, picked)
    if picked == 'buy' then return buy(src, id) end
    if picked == 'sell' then return sell(src, id) end
    if picked == 'ring' then return ring(src, id) end
    local home, what, who = owned[id], picked:match('^(%a+):(.+)$')
    if not home or home.owner ~= Framework.charId(src) then return end
    if what == 'give' then
        local other = tonumber(who) --[[@as integer]]
        local char = Framework.charId(other)
        if not char or not Guard.near(other, homes[id].door, 8.0) then return end
        home.keys[char] = nameOf(other)
        mine(other)
    elseif what == 'take' then
        home.keys[who] = nil
        for _, player in ipairs(GetPlayers()) do mine(tonumber(player) --[[@as integer]]) end
    end
    save(id)
end

RegisterNetEvent('{{name}}:homeDoor', function(id)
    local src = source
    local place = type(id) == 'string' and homes[id]
    if not place or inside[src] or not Guard.allow(src, 'home', 1, 3) or not Framework.charId(src) or not Guard.near(src, place.door, REACH) then return end
    Menu.show(src, window(src, id), function(_, picked)
        if picked == 'enter' then
            if hasKey(src, id) then enter(src, id) end
            return nil
        end
        local text, good = act(src, id, tostring(picked))
        return window(src, id), text, good
    end, { coords = place.door, distance = REACH })
end)

RegisterNetEvent('{{name}}:homeLeave', function()
    local src = source
    local id = inside[src]
    if id and Guard.allow(src, 'home', 1, 3) and Guard.near(src, config.insides[homes[id].inside].door.xyz, REACH, Buckets.of('home:' .. id)) then leave(src) end
end)

local BAG <const> = 'ox_inventory'
local STASH <const> = '{{ident}}_home_'

---@return boolean
local function hasStash() return config.stash ~= false and GetResourceState(BAG) == 'started' end

RegisterNetEvent('{{name}}:homeStash', function()
    local src = source
    local id = inside[src]
    if not id or not hasStash() or not hasKey(src, id) or not Guard.allow(src, 'home', 1, 3) then return end
    if not Guard.near(src, config.insides[homes[id].inside].stash, REACH, Buckets.of('home:' .. id)) then return end
    exports[BAG]:forceOpenInventory(src, 'stash', STASH .. id)
end)

CreateThread(function()
    if not hasStash() then return end
    for id, home in pairs(homes) do exports[BAG]:RegisterStash(STASH .. id, home.label, config.stash.slots, config.stash.weight, false) end
    -- A client may ask ox_inventory for any stash by its name: only somebody inside with a key gets this one.
    exports[BAG]:registerHook('openInventory', function(payload)
        local id = tostring(payload.inventoryId):sub(#STASH + 1)
        return inside[payload.source] == id and hasKey(payload.source, id)
    end, { inventoryFilter = { '^' .. STASH } })
end)

---Whoever left the game inside wakes up at the door of the home.
Framework.onLoad(function(src)
    local me = Framework.charId(src)
    if not me then return end
    mine(src)
    local id = GetResourceKvpString('homeIn:' .. me)
    if not id then return end
    DeleteResourceKvp('homeIn:' .. me)
    if homes[id] then
        local door = homes[id].door
        SetTimeout(3000, function() TriggerClientEvent('{{name}}:homeMove', src, vector4(door.x, door.y, door.z, 0.0), false) end)
    end
end)

Framework.onLeave(function(src)
    local id, me = inside[src], Framework.charId(src)
    if not id then return end
    inside[src] = nil
    if me then SetResourceKvp('homeIn:' .. me, id) end
    if GetPlayerName(src) then SetPlayerRoutingBucket(src, 0) end
    clear(id)
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for src, id in pairs(inside) do
        local door = homes[id].door
        SetPlayerRoutingBucket(src, 0)
        SetEntityCoords(GetPlayerPed(src), door.x, door.y, door.z, false, false, false, false)
    end
end)
