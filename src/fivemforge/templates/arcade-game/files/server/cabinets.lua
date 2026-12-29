-- Where the machines stand and who sits at which. The ones of config/cabinets.lua, and the ones an admin placed in the game.
Cabinets = {}

---@type table<integer, { x: number, y: number, z: number, w: number, machine: string, game: string, placed: boolean? }>
local machines = {}
local seats = {} ---@type table<integer, integer> machine: player
local count = 0

---@param one table
local function add(one)
    if not Config.Machines[one.machine] or not Config.Games[one.game] then
        return print(('^3config/cabinets.lua: a machine "%s" with the game "%s" does not exist^7'):format(one.machine, one.game))
    end
    count = count + 1
    machines[count] = one
end

for _, one in ipairs(Config.Cabinets) do
    add({ x = one.coords.x, y = one.coords.y, z = one.coords.z, w = one.coords.w, machine = one.machine, game = one.game })
end
for _, one in ipairs(json.decode(GetResourceKvpString('machines') or '[]')) do
    one.placed = true
    add(one)
end

---@param to integer a player, or -1
local function show(to)
    local list = {}
    for id, one in pairs(machines) do
        list[#list + 1] = {
            id = id, x = one.x, y = one.y, z = one.z, w = one.w, machine = one.machine, game = one.game,
            player = seats[id] and Games.nameOf(seats[id]) or nil,
        }
    end
    TriggerClientEvent('{{name}}:machines', to, list)
end

local function keep()
    local placed = {}
    for _, one in pairs(machines) do
        if one.placed then placed[#placed + 1] = { x = one.x, y = one.y, z = one.z, w = one.w, machine = one.machine, game = one.game } end
    end
    SetResourceKvp('machines', json.encode(placed))
end

---The game of the machine this player sits at, and stands in front of.
---@param src integer
---@return string?
function Cabinets.game(src)
    for id, player in pairs(seats) do
        local one = machines[id]
        if player == src then return Guard.near(src, vector3(one.x, one.y, one.z), 4.0) and one.game or nil end
    end
end

---@param src integer
local function leave(src)
    local mine
    for id, player in pairs(seats) do
        if player == src then mine = id break end
    end
    if not mine then return end
    seats[mine] = nil
    TriggerClientEvent('{{name}}:taken', -1, mine, nil)
end

function Games.actions.sit(src, data)
    local id = Guard.int(data.machine, 1, count)
    local one = id and machines[id]
    if not one or not Guard.near(src, vector3(one.x, one.y, one.z), 4.0) then return { problem = 'too_far' } end
    if seats[id] and seats[id] ~= src then return { problem = 'taken', name = Games.nameOf(seats[id]) } end

    leave(src)
    seats[id] = src
    TriggerClientEvent('{{name}}:taken', -1, id, Games.nameOf(src))
    return { ok = true }
end

RegisterNetEvent('{{name}}:left', function()
    leave(source)
end)

RegisterNetEvent('{{name}}:machines', function()
    local src = source
    if Guard.allow(src, 'machines', 0.2, 3) then show(src) end
end)

AddEventHandler('playerDropped', function()
    leave(source)
end)

-- For admins: only who has the right `command.{{ident}}_place` in server.cfg can use these --------------------------------------

---@param src integer
---@param text string
local function say(src, text)
    if src == 0 then return print(text) end
    TriggerClientEvent('chat:addMessage', src, { args = { '{{title}}', text } })
end

---@param list table<string, any>
---@return string
local function names(list)
    local out = {}
    for name in pairs(list) do out[#out + 1] = name end
    table.sort(out)
    return table.concat(out, ', ')
end

RegisterCommand('{{ident}}_place', function(src, args)
    local game, machine = args[1] or Config.First, args[2] or 'classic'
    if src == 0 or not Config.Games[game] or not Config.Machines[machine] then
        return say(src, locale('place_help', '{{ident}}', names(Config.Games), names(Config.Machines)))
    end

    -- In front of the admin, with the glass towards them. A character's coordinates are a metre above the ground.
    local ped = GetPlayerPed(src)
    local at, heading = GetEntityCoords(ped), GetEntityHeading(ped)
    local way = math.rad(heading)
    add({ x = at.x - math.sin(way) * 1.1, y = at.y + math.cos(way) * 1.1, z = at.z - 1.0, w = heading, machine = machine, game = game, placed = true })
    keep()
    show(-1)
    say(src, locale('placed', '{{ident}}'))
end, true)

RegisterCommand('{{ident}}_remove', function(src)
    if src == 0 then return end
    local here = GetEntityCoords(GetPlayerPed(src))
    local near, least = nil, 4.0
    for id, one in pairs(machines) do
        local distance = #(here - vector3(one.x, one.y, one.z))
        if one.placed and distance < least then near, least = id, distance end
    end
    if not near then return say(src, locale('none_near')) end

    machines[near], seats[near] = nil, nil
    keep()
    show(-1)
    say(src, locale('removed'))
end, true)
