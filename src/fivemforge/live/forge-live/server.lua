-- The server half of `fivemforge live`. Whoever holds the token can run any code here, so this resource
-- answers only on this PC, only with the token of this installation, and only on a small server that is not listed.

local NAME = GetCurrentResourceName()
local TOKEN = (LoadResourceFile(NAME, 'token.txt') or ''):match('^%s*(%x+)%s*$')
local MAX_SLOTS = 10

local function refusal()
    if not TOKEN or #TOKEN < 32 then return 'token.txt is missing; install it again with: fivemforge live install' end
    local slots = GetConvarInt('sv_maxClients', 30)
    if slots > MAX_SLOTS then return ('sv_maxClients is %d; it only works up to %d'):format(slots, MAX_SLOTS) end
    if GetConvar('sv_master1', '') ~= '' then return 'this server is in the public list; it needs sv_master1 "" in server.cfg' end
end

local why = refusal()
if why then
    print(('^1%s does nothing: %s^7'):format(NAME, why))
    return
end

SetConvarReplicated('forge_live', '1') -- tells the client half that this is a server it may work on

-- ---- console output ------------------------------------------------------------------------------------

local lines, total, open = {}, 0, ''

RegisterConsoleListener(function(channel, message)
    open = open .. message
    while true do
        local line, rest = open:match('^(.-)\n(.*)$')
        if not line then break end
        open = rest
        total = total + 1
        lines[total] = ('[%s] %s'):format(channel, line)
        lines[total - 2000] = nil
    end
end)

local function since(cursor)
    local out = {}
    for i = math.max(cursor + 1, total - 1999), total do out[#out + 1] = lines[i] end
    return out
end

-- ---- questions to a player's game ------------------------------------------------------------------------

local waiting, serial = {}, 0

local function newId()
    serial = serial + 1
    return ('%d%06x%06x'):format(serial, math.random(0, 0xffffff), math.random(0, 0xffffff))
end

local function playerFor(args)
    local id = tonumber(args.player) or tonumber(GetPlayers()[1])
    if not id then error('no player is connected', 0) end
    if not GetPlayerName(id) then error(('there is no player %d'):format(id), 0) end
    return id
end

local function ask(player, op, args, seconds)
    local id, answer = newId(), promise.new()
    waiting[id] = { player = player, promise = answer }
    TriggerClientEvent('forge-live:ask', player, id, op, args)
    SetTimeout((seconds or 15) * 1000, function()
        if waiting[id] then
            waiting[id] = nil
            local text = 'the game of player %d did not answer within %d s; is it loaded and not paused?'
            answer:resolve({ failed = text:format(player, seconds or 15) })
        end
    end)
    local r = Citizen.Await(answer)
    if r.failed then error(r.failed, 0) end
    return r.value
end

RegisterNetEvent('forge-live:answer', function(id, value, failed)
    local w = type(id) == 'string' and waiting[id]
    if not w or w.player ~= source then return end
    waiting[id] = nil
    w.promise:resolve({ value = value, failed = type(failed) == 'string' and failed or nil })
end)

AddEventHandler('playerDropped', function(reason)
    local player = source
    for id, w in pairs(waiting) do
        if w.player == player then
            waiting[id] = nil
            w.promise:resolve({ failed = ('player %d left the game: %s'):format(player, reason) })
        end
    end
end)

-- ---- entities -----------------------------------------------------------------------------------------------

local POOLS = { vehicle = 'CVehicle', ped = 'CPed', object = 'CObject' }
local KINDS = { 'ped', 'vehicle', 'object' }
local spawned = {}

local function describe(entity)
    local owner = NetworkGetEntityOwner(entity)
    local kind = KINDS[GetEntityType(entity)]
    return {
        net = NetworkGetNetworkIdFromEntity(entity),
        kind = kind,
        model = GetEntityModel(entity) & 0xffffffff,
        pos = Live.pos(GetEntityCoords(entity)),
        heading = Live.round(GetEntityHeading(entity), 1),
        owner = owner and owner > 0 and owner or nil,
        player = kind == 'ped' and IsPedAPlayer(entity) and owner or nil,
        script = GetEntityPopulationType(entity) == 7 or nil,
        bucket = GetEntityRoutingBucket(entity),
        plate = kind == 'vehicle' and GetVehicleNumberPlateText(entity) or nil,
    }
end

local function entityFor(net)
    local entity = tonumber(net) and NetworkGetEntityFromNetworkId(tonumber(net)) or 0
    if entity == 0 or not DoesEntityExist(entity) then error(('there is no entity with network id %s'):format(tostring(net)), 0) end
    return entity
end

-- ---- operations ------------------------------------------------------------------------------------------------

local ops = {}

function ops.status()
    local stopped, started = {}, 0
    for i = 0, GetNumResources() - 1 do
        local name = GetResourceByFindIndex(i)
        if name and GetResourceState(name) == 'started' then started = started + 1 elseif name then stopped[#stopped + 1] = name end
    end
    return { version = GetConvar('version', ''), slots = GetConvarInt('sv_maxClients', 30), players = #GetPlayers(),
        onesync = GetConvar('onesync', ''),
        started = started, not_started = stopped, uptime = GetGameTimer() // 1000 }
end

function ops.players()
    local out = {}
    for _, id in ipairs(GetPlayers()) do
        local ped = GetPlayerPed(id)
        local vehicle = ped ~= 0 and GetVehiclePedIsIn(ped, false) or 0
        out[#out + 1] = {
            id = tonumber(id), name = GetPlayerName(id), ping = GetPlayerPing(id), bucket = GetPlayerRoutingBucket(id),
            fivem = GetPlayerIdentifierByType(id, 'fivem'), license = GetPlayerIdentifierByType(id, 'license'),
            pos = ped ~= 0 and Live.pos(GetEntityCoords(ped)) or nil,
            vehicle = vehicle ~= 0 and NetworkGetNetworkIdFromEntity(vehicle) or nil,
        }
    end
    return { players = out }
end

function ops.lua(args)
    if type(args.code) ~= 'string' or args.code == '' then error('no code', 0) end
    if args.side == 'client' then return ask(playerFor(args), 'lua', { code = args.code }, args.seconds) end
    return Live.run(args.code)
end

function ops.command(args)
    if type(args.line) ~= 'string' then error('no command', 0) end
    local cursor = total
    for line in args.line:gmatch('[^\n]+') do ExecuteCommand(line) end
    local most = GetGameTimer() + math.floor((tonumber(args.seconds) or 1) * 1000)
    if not args.resource then
        Wait(most - GetGameTimer())
    else -- done when it runs and the console has been quiet for 0.7 seconds; a resource that does not start uses the whole time
        local last, quiet = total, 0
        while GetGameTimer() < most and quiet < 700 do
            Wait(50)
            quiet = (GetResourceState(args.resource) == 'started' and total == last) and quiet + 50 or 0
            last = total
        end
    end
    return { lines = since(cursor), state = args.resource and GetResourceState(args.resource) or nil }
end

function ops.log(args)
    local cursor = tonumber(args.cursor) or 0
    return { lines = since(cursor), cursor = total }
end

function ops.entities(args)
    local near = args.near and playerFor({ player = args.near })
    local center = near and GetEntityCoords(GetPlayerPed(near))
    local model = args.model and (tonumber(args.model) or joaat(args.model)) & 0xffffffff
    local rows, count = {}, { vehicle = 0, ped = 0, object = 0 }
    for kind, pool in pairs(POOLS) do
        if not args.kind or args.kind == kind then
            for _, entity in ipairs(GetGamePool(pool)) do
                if DoesEntityExist(entity) then
                    local away = center and #(GetEntityCoords(entity) - center)
                    if (not model or GetEntityModel(entity) & 0xffffffff == model) and (not away or away <= (tonumber(args.radius) or 100.0))
                        and (not args.script or GetEntityPopulationType(entity) == 7) then
                        count[kind] = count[kind] + 1
                        local row = describe(entity)
                        row.away = away and Live.round(away, 1)
                        rows[#rows + 1] = row
                    end
                end
            end
        end
    end
    table.sort(rows, function(a, b) return (a.away or a.net) < (b.away or b.net) end)
    local out = {}
    for i = 1, math.min(#rows, tonumber(args.limit) or 30) do out[i] = rows[i] end
    return { count = count, entities = out }
end

function ops.entity(args)
    local entity = entityFor(args.net)
    local out = describe(entity)
    out.rotation, out.velocity = Live.pos(GetEntityRotation(entity)), Live.pos(GetEntityVelocity(entity))
    out.first_owner = NetworkGetFirstEntityOwner(entity)
    out.health = GetEntityHealth(entity)
    if out.kind == 'vehicle' then
        out.type = GetVehicleType(entity)
        out.engine, out.body = Live.round(GetVehicleEngineHealth(entity), 0), Live.round(GetVehicleBodyHealth(entity), 0)
        out.lock = GetVehicleDoorLockStatus(entity)
    end
    out.state = {}
    local bag = 'entity:' .. out.net
    for _, key in ipairs(GetStateBagKeys(bag)) do out.state[key] = Live.plain(GetStateBagValue(bag, key)) end
    return out
end

function ops.tp(args)
    local target = args.to and playerFor({ player = args.to })
    if target then
        local c = GetEntityCoords(GetPlayerPed(target))
        args.x, args.y, args.z = c.x + 1.0, c.y + 1.0, c.z
    end
    return ask(playerFor(args), 'tp', { x = args.x, y = args.y, z = args.z, heading = args.heading, waypoint = args.waypoint }, 25)
end

function ops.spawn(args)
    local player = playerFor(args)
    local plan = ask(player, 'model', { model = args.model, x = args.x, y = args.y, z = args.z, heading = args.heading }, 25)
    local model = plan.hash
    local entity
    if plan.kind == 'vehicle' then
        entity = CreateVehicleServerSetter(model, plan.type, plan.x, plan.y, plan.z, plan.heading)
    elseif plan.kind == 'ped' then
        entity = CreatePed(4, model, plan.x, plan.y, plan.z, plan.heading, true, true)
    else
        entity = CreateObjectNoOffset(model, plan.x, plan.y, plan.z, true, true, false)
    end
    local tries = 0
    while not DoesEntityExist(entity) and tries < 100 do
        Wait(50)
        tries = tries + 1
    end
    if not DoesEntityExist(entity) then error('the server could not create it; the area may hold no player', 0) end
    SetEntityRoutingBucket(entity, GetPlayerRoutingBucket(player))
    spawned[#spawned + 1] = entity
    local net = NetworkGetNetworkIdFromEntity(entity)
    if plan.kind == 'vehicle' and args.enter then ask(player, 'enter', { net = net }, 15) end
    return describe(entity)
end

function ops.clear()
    local n = 0
    for _, entity in ipairs(spawned) do
        if DoesEntityExist(entity) then
            DeleteEntity(entity)
            n = n + 1
        end
    end
    spawned = {}
    return { deleted = n }
end

function ops.shot(args)
    local player = playerFor(args)
    local r = ask(player, 'shot', { width = args.width, png = args.png, quality = args.quality,
        at = args.at, look = args.look, fov = args.fov }, 90)
    r.player = player
    return r
end

local pins, pinSerial = {}, 0
local MAX_PINS, MAX_PIN_IMAGE = 50, 4 * 1024 * 1024

RegisterNetEvent('forge-live:pin', function(payload)
    local src = tonumber(source)
    if not src or src <= 0 or type(payload) ~= 'table' then return end
    if type(payload.image) == 'string' and #payload.image > MAX_PIN_IMAGE then payload.image = nil end
    pinSerial = pinSerial + 1
    pins[#pins + 1] = {
        id = pinSerial,
        time = os.time(),
        player = src,
        name = GetPlayerName(src) or tostring(src),
        note = type(payload.note) == 'string' and payload.note:sub(1, 500) or '',
        pos = payload.pos,
        heading = payload.heading,
        zone = payload.zone,
        street = payload.street,
        interior = payload.interior,
        room = payload.room,
        look = payload.look,
        image = payload.image,
        width = payload.width,
        height = payload.height,
    }
    while #pins > MAX_PINS do table.remove(pins, 1) end
end)

function ops.pins(args)
    local out = {}
    for i = 1, #pins do out[i] = pins[i] end
    if args.drop then -- the ones that were saved, not those made since
        local gone = {}
        for _, id in ipairs(args.drop) do gone[id] = true end
        for i = #pins, 1, -1 do
            if gone[pins[i].id] then table.remove(pins, i) end
        end
        return { left = #pins }
    end
    return { pins = out, total = #out }
end

for _, op in ipairs({ 'handling', 'frames', 'where', 'look', 'probe', 'show', 'attach', 'ped', 'quit' }) do
    ops[op] = function(args) return ask(playerFor(args), op, args, (tonumber(args.seconds) or 0) + 15) end
end

-- Bound the dev request before forwarding it. Placement sessions belong to one client.
function ops.place(args)
    local id = args.player
    if id ~= nil and (type(id) ~= 'number' or id < 1 or id > 65535 or id % 1 ~= 0) then
        error('choose a connected player ID with live players', 0)
    end
    if type(args.mode) ~= 'string' or #args.mode > 12 or #json.encode(args) > 16384 then
        error('expected a placement command under 16 KiB', 0)
    end
    if args.mode == 'load' and (type(args.items) ~= 'table' or #args.items < 1 or #args.items > Live.LIMIT) then
        error(('load 1 to %d confirmed things'):format(Live.LIMIT), 0)
    end
    return ask(playerFor(args), 'place', args, 15)
end

-- ---- what was placed stays: one file for each player, in this folder -----------------------------------------------------------

-- The name of the file says nothing about the person.
local function fileOf(player)
    return ('placed-%08x'):format(joaat(GetPlayerIdentifierByType(player, 'license') or GetPlayerName(player) or '') & 0xffffffff)
end

local function rowsIn(name)
    local good, doc = pcall(json.decode, LoadResourceFile(NAME, name) or '')
    return good and type(doc) == 'table' and type(doc.items) == 'table' and #doc.items > 0 and doc.items or nil
end

local function write(name, items)
    SaveResourceFile(NAME, name, json.encode({ format = 'forge-place-v1', items = items }), -1)
end

RegisterNetEvent('forge-live:placed', function(items, fresh)
    local player = source
    if type(items) ~= 'table' or #items > Live.LIMIT then return end
    local rows = {}
    for i = 1, #items do
        local ok, r = pcall(Live.row, items[i])
        if not ok then return end
        rows[i] = r
    end
    local name = fileOf(player)
    local old = fresh == true and rowsIn(name .. '.json')
    if old then write(name .. '.before.json', old) end -- of the last session, and nobody asked for it to go
    write(name .. '.json', rows)
end)

RegisterNetEvent('forge-live:resume', function()
    local player = source
    local name = fileOf(player)
    local rows = rowsIn(name .. '.json')
    TriggerLatentClientEvent('forge-live:placed', player, 120000, rows or rowsIn(name .. '.before.json') or {}, not rows)
end)

function ops.placed(args)
    local name = fileOf(playerFor(args))
    return { items = rowsIn(name .. '.json') or rowsIn(name .. '.before.json') or {} }
end

-- ---- one event of a resource, as a player sends it ---------------------------------------------------------------------------------

function ops.event(args)
    if type(args.name) ~= 'string' or #args.name > 200 or args.name:sub(1, 11) == 'forge-live:' then error('which event?', 0) end
    if type(args.calls) ~= 'table' or #args.calls < 1 or #args.calls > 40 then error('1 to 40 calls', 0) end
    local player, cursor = playerFor(args), total
    local before = #GetPlayers()
    ask(player, 'event', { name = args.name, calls = args.calls, pause = tonumber(args.pause) }, 30)
    Wait(math.max(200, math.min(10000, (tonumber(args.seconds) or 1) * 1000)))
    return { player = player, sent = #args.calls, lines = since(cursor), left = #GetPlayers() < before or nil }
end

-- ---- HTTP ----------------------------------------------------------------------------------------------------------

-- '127.0.0.1:50000', '[::1]:50000', '::ffff:127.0.0.1:50000'
local function here(address)
    address = tostring(address or ''):gsub('^%[', ''):gsub('^::ffff:', '')
    return address:match('^127%.%d+%.%d+%.%d+:?%d*$') or address:match('^::1%]?$') or address:match('^::1%]:%d+$')
end

local function header(headers, name)
    for k, v in pairs(headers or {}) do
        if k:lower() == name then return v end
    end
end

-- compares every character, so the time taken says nothing about how much was right
local function same(a, b)
    if type(a) ~= 'string' or #a ~= #b then return false end
    local diff = 0
    for i = 1, #a do diff = diff | (a:byte(i) ~ b:byte(i)) end
    return diff == 0
end

local function answer(res, status, value)
    res.writeHead(status, { ['Content-Type'] = 'application/json; charset=utf-8', ['Cache-Control'] = 'no-store' })
    res.send(json.encode(value))
end

SetHttpHandler(function(req, res)
    -- a proxy on this PC connects from loopback for strangers, and says so
    local proxied = header(req.headers, 'x-forwarded-for') or header(req.headers, 'forwarded') or header(req.headers, 'cf-connecting-ip')
    if not here(req.address) or proxied then
        return answer(res, 403, { error = 'only from this PC' })
    end
    if req.method ~= 'POST' then return answer(res, 405, { error = 'POST only' }) end

    if not same(header(req.headers, 'x-forge-token'), TOKEN) then return answer(res, 401, { error = 'wrong token' }) end
    local stop = refusal()
    if stop then return answer(res, 403, { error = stop }) end
    local op = ops[req.path:sub(2)]
    if not op then return answer(res, 404, { error = 'unknown operation' }) end

    req.setDataHandler(function(body)
        local good, args = pcall(json.decode, body)
        if not good or type(args) ~= 'table' then return answer(res, 400, { error = 'the body is not a JSON object' }) end
        CreateThread(function()
            local ok, out = pcall(op, args)
            answer(res, 200, ok and { ok = true, result = out } or { ok = false, error = tostring(out) })
        end)
    end)
end)

AddEventHandler('onResourceStop', function(name)
    if name == NAME then ops.clear() end
end)

print(('^3%s is running: development only. `fivemforge live remove` takes it out.^7'):format(NAME))
