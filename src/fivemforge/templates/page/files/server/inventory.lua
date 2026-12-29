-- The bags live here. A client only names slots; every move is checked against what is really there.
-- They are saved in this resource's own key-value store, so no database is needed. Replace `load` and `save` when you have one.
---@class Bag
---@field label string
---@field slots integer
---@field weight integer the most it holds, in grams
---@field items table<integer, { name: string, count: integer }> by slot
---@field key string? under which it is saved
---@field coords vector3? where it lies, for bags on the ground
---@field till integer? when that ground is swept

local bags = {} ---@type table<string, Bag>
local watching = {} ---@type table<integer, string> player: the second bag that player looks into
local lastDrop = 0

---@param id string
---@param label string
---@param slots integer
---@param weight integer
---@return Bag
---@return boolean new nothing was saved under this id
local function load(id, label, slots, weight)
    if bags[id] then return bags[id], false end

    local saved, items = GetResourceKvpString(id), {}
    for slot, item in pairs(saved and json.decode(saved) or {}) do
        if Config.Items[item.name] then items[tonumber(slot)] = item end -- an item that left the config disappears
    end
    bags[id] = { label = label, slots = slots, weight = weight, items = items, key = id }
    return bags[id], not saved
end

---@param bag Bag
local function save(bag)
    if not bag.key then return end
    local kept = {} -- text keys: a list with holes does not survive JSON
    for slot, item in pairs(bag.items) do kept[tostring(slot)] = item end
    SetResourceKvp(bag.key, json.encode(kept))
end

---@param bag Bag
---@return integer grams
local function weighs(bag)
    local sum = 0
    for _, item in pairs(bag.items) do sum = sum + Config.Items[item.name].weight * item.count end
    return sum
end

---Puts as much as fits into a bag: first onto stacks, then into free slots.
---@param bag Bag
---@param name string
---@param count integer
---@return integer fitted
local function put(bag, name, count)
    local kind = Config.Items[name]
    if kind.weight > 0 then count = math.max(0, math.min(count, (bag.weight - weighs(bag)) // kind.weight)) end

    local left = count
    for _, stacks in ipairs({ true, false }) do
        for slot = 1, bag.slots do
            local item = bag.items[slot]
            if left > 0 and (stacks and item and item.name == name or not stacks and not item) then
                local more = math.min(left, kind.stack - (item and item.count or 0))
                if more > 0 then bag.items[slot], left = { name = name, count = (item and item.count or 0) + more }, left - more end
            end
        end
    end
    return count - left
end

---@param bag Bag
---@param slot integer
---@param count integer
local function take(bag, slot, count)
    local item = bag.items[slot]
    item.count = item.count - count
    if item.count == 0 then bag.items[slot] = nil end
end

---@param src integer
---@return Bag?
local function own(src)
    local license = GetPlayerIdentifierByType(src, 'license')
    if not license then return nil end

    local bag, new = load('bag:' .. license, '', Config.Slots, Config.MaxWeight)
    if new then
        for _, start in ipairs(Config.Start) do put(bag, start.item, start.count) end
        save(bag)
    end
    return bag
end

---The bag beside the player: a stash, what lies here on the ground, or empty ground.
---@param src integer
---@return string id
---@return Bag
local function beside(src)
    for name, stash in pairs(Config.Stashes) do
        if Guard.near(src, stash.coords, Config.StashDistance + 1.0) then
            local id = 'stash:' .. name .. (stash.owner and ':' .. GetPlayerIdentifierByType(src, 'license') or '')
            return id, (load(id, stash.label, stash.slots, stash.weight))
        end
    end
    for id, bag in pairs(bags) do
        if bag.till and Guard.near(src, bag.coords, Config.DropDistance) then return id, bag end
    end
    return 'ground', { label = '', slots = 20, weight = 500000, items = {} }
end

---What the page gets. Labels and pictures come from the config, so the page needs no list of its own.
---@param id string
---@param bag Bag
local function shown(id, bag)
    local items = {}
    for slot, item in pairs(bag.items) do
        local kind = Config.Items[item.name]
        items[#items + 1] = {
            slot = slot, name = item.name, count = item.count, label = kind.label, weight = kind.weight, stack = kind.stack,
            icon = kind.icon, image = kind.image, use = kind.use, text = kind.text,
        }
    end
    return { id = id, label = bag.label, slots = bag.slots, weight = bag.weight, items = items }
end

---@param src integer
---@param first boolean? opens the page
local function show(src, first)
    local mine = own(src)
    if not mine then return end
    local id, bag = beside(src)
    if first or watching[src] then watching[src] = id end
    TriggerClientEvent('{{name}}:bags', src, { shown('me', mine), shown(id, bag) }, first == true)
end

---Everybody who looks into this bag sees the change.
---@param id string
local function refresh(id)
    for src, open in pairs(watching) do
        if open == id then show(src) end
    end
end

---@param to integer a player, or -1
local function tellDrops(to)
    local all = {}
    for id, bag in pairs(bags) do
        if bag.till then all[id] = bag.coords end
    end
    TriggerClientEvent('{{name}}:drops', to, all)
end

---@param src integer
---@param text string a key in locales/
---@param good boolean?
local function say(src, text, good)
    TriggerClientEvent('{{name}}:said', src, text, good == true)
end

---Carries out a move between slots that exist. Returns why not, or nil when it is done.
---@param from Bag
---@param a integer
---@param to Bag
---@param b integer
---@param count integer
---@return string? problem
local function move(from, a, to, b, count)
    local item, there = from.items[a], to.items[b]
    local kind = Config.Items[item.name]
    local swap = there and there.name ~= item.name
    if swap then count = item.count end -- two different things change places, whole stacks

    if from ~= to then
        local back = swap and Config.Items[there.name].weight * there.count or 0
        if weighs(to) - back + kind.weight * count > to.weight then return 'too_heavy' end
        if weighs(from) - kind.weight * count + back > from.weight then return 'too_heavy' end
    end
    if swap then
        from.items[a], to.items[b] = there, item
        return nil
    end

    local have = there and there.count or 0
    count = math.min(count, kind.stack - have)
    if count < 1 then return 'no_room' end
    to.items[b] = { name = item.name, count = have + count }
    take(from, a, count)
end

RegisterNetEvent('{{name}}:open', function()
    local src = source
    if Guard.allow(src, 'open', 2, 4) then show(src, true) end
end)

RegisterNetEvent('{{name}}:closed', function()
    watching[source] = nil
end)

RegisterNetEvent('{{name}}:drops', function()
    local src = source
    if Guard.allow(src, 'drops', 0.2, 2) then tellDrops(src) end
end)

RegisterNetEvent('{{name}}:move', function(from, to, count)
    local src = source
    if not Guard.allow(src, 'move', 8, 16) or type(from) ~= 'table' or type(to) ~= 'table' then return end

    -- Only two bags can be meant: the own one, and the one that is really beside the player.
    local mine, id, other = own(src), beside(src)
    local function meant(side) return side.bag == 'me' and mine or side.bag == id and other or nil end
    local source_, target = meant(from), meant(to)
    if not mine or not source_ or not target then return show(src) end

    local a, b = Guard.int(from.slot, 1, source_.slots), Guard.int(to.slot, 1, target.slots)
    count = a and source_.items[a] and Guard.int(count, 1, source_.items[a].count)
    if not a or not b or not count or source_ == target and a == b then return show(src) end

    local problem = move(source_, a, target, b, count)
    if problem then
        say(src, problem)
        return show(src)
    end

    if id == 'ground' and target == other then -- the first thing on this piece of ground
        lastDrop = lastDrop + 1
        id = 'drop:' .. lastDrop
        other.coords, other.till = GetEntityCoords(GetPlayerPed(src)), os.time() + Config.DropMinutes * 60
        bags[id] = other
        refresh('ground') -- who stands here with an open bag sees it lie there
    end
    if other.till and not next(other.items) then bags[id] = nil end
    if other.till then tellDrops(-1) end
    save(mine)
    save(other)
    show(src)
    refresh(id)
end)

RegisterNetEvent('{{name}}:use', function(slot)
    local src = source
    if not Guard.allow(src, 'use', 1, 3) then return end
    local bag = own(src)
    slot = bag and Guard.int(slot, 1, bag.slots)
    local name = slot and bag.items[slot] and bag.items[slot].name
    if not name or not Config.Items[name].use then return end

    if Config.Items[name].stack > 1 then -- what comes in stacks is used up, a phone stays
        take(bag, slot, 1)
        save(bag)
    end
    TriggerClientEvent('{{name}}:used', src, name)
    TriggerEvent('{{name}}:used', src, name) -- for your other server scripts
    if watching[src] then show(src) end
end)

RegisterNetEvent('{{name}}:give', function(target, slot, count)
    local src = source
    target = Guard.int(target, 1, 65535)
    if not Guard.allow(src, 'give', 1, 3) or not target or target == src or not GetPlayerName(target) then return end

    local mine, theirs = own(src), own(target)
    if not mine or not theirs then return end
    if not Guard.near(src, GetEntityCoords(GetPlayerPed(target)), Config.GiveDistance + 1.5) then return say(src, 'nobody_near') end

    slot = Guard.int(slot, 1, mine.slots)
    local item = slot and mine.items[slot]
    count = item and Guard.int(count, 1, item.count)
    if not count then return end

    local fitted = put(theirs, item.name, count)
    if fitted == 0 then return say(src, 'no_room') end
    take(mine, slot, fitted)
    save(mine)
    save(theirs)
    say(src, 'given', true)
    show(src)
    if watching[target] then show(target) end
end)

-- For your other server scripts ---------------------------------------------------------------------------------------------

---@param src integer
---@param name string
---@return integer
local function countOf(src, name)
    local sum, bag = 0, own(src)
    for _, item in pairs(bag and bag.items or {}) do
        if item.name == name then sum = sum + item.count end
    end
    return sum
end

---exports['{{name}}']:count(src, 'water')
exports('count', countOf)

---exports['{{name}}']:add(src, 'water', 2) gives back how many fitted
exports('add', function(src, name, count)
    local bag = own(src)
    if not bag or not Config.Items[name] or not Guard.int(count, 1, 1000000) then return 0 end
    local fitted = put(bag, name, count)
    save(bag)
    if watching[src] then show(src) end
    return fitted
end)

---exports['{{name}}']:remove(src, 'water', 1) gives back true, or false and takes nothing
exports('remove', function(src, name, count)
    if not Guard.int(count, 1, 1000000) or countOf(src, name) < count then return false end
    local bag = own(src) ---@cast bag Bag
    for slot = 1, bag.slots do
        local item = bag.items[slot]
        if item and item.name == name and count > 0 then
            local part = math.min(count, item.count)
            take(bag, slot, part)
            count = count - part
        end
    end
    save(bag)
    if watching[src] then show(src) end
    return true
end)

AddEventHandler('playerDropped', function()
    local license = GetPlayerIdentifierByType(source, 'license')
    if license then bags['bag:' .. license] = nil end
    watching[source] = nil
end)

CreateThread(function()
    while true do
        Wait(60000)
        local swept = false
        for id, bag in pairs(bags) do
            if bag.till and bag.till < os.time() then bags[id], swept = nil, true end
        end
        if swept then tellDrops(-1) end
    end
end)
