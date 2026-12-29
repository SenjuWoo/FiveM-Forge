-- Server half of `fivemforge host mailbox`: dependency-free SFTP file mailbox.
-- Polls request.json in its own resource folder every 250 ms via LoadResourceFile,
-- remembers the request id present at startup so restarts never replay old tasks,
-- runs one operation, and writes answer.json via SaveResourceFile.

local NAME = GetCurrentResourceName()
local MAX_LINES = 1000
local POLL_MS = 250
local REQUEST_FILE = 'request.json'
local ANSWER_FILE = 'answer.json'

local STARTUP_CONVARS = {
    ['sv_licensekey'] = true,
    ['sv_enforcegamebuild'] = true,
    ['onesync'] = true,
    ['sv_maxclients'] = true,
    ['sv_master1'] = true,
    ['gamename'] = true,
    ['endpoint_add_tcp'] = true,
    ['endpoint_add_udp'] = true,
    ['resources_usesystemchat'] = true,
}

local function isSecretConvar(name)
    local low = tostring(name or ''):lower()
    for _, pat in ipairs({ 'key', 'token', 'password', 'secret', 'webhook', 'connection_string', 'rcon' }) do
        if low:find(pat, 1, true) then return true end
    end
    return false
end

local PROTECTED = {
    [NAME:lower()] = true,
    ['oxmysql'] = true,
    ['mysql-async'] = true,
    ['ghmattimysql'] = true,
    ['es_extended'] = true,
    ['qb-core'] = true,
    ['qbx_core'] = true,
    ['ox_core'] = true,
    ['nd_core'] = true,
    ['core'] = true,
    ['vrp'] = true,
    ['ox_lib'] = true,
}

local function maskLine(s)
    s = tostring(s or '')
    s = s:gsub('cfxk_[%w_%-]+', '[redacted:key]')
    s = s:gsub('https?://[^%s"\']*discord[^%s"\']*/api/webhooks/[^%s"\']+', '[redacted:webhook]')
    s = s:gsub('mysql://[^%s"\']+', '[redacted:mysql]')
    s = s:gsub('([Pp][Aa][Ss][Ss][Ww][Oo][Rr][Dd]%s*[=:]%s*)[^;%s"\']+', '%1[redacted]')
    s = s:gsub('(%d+%.%d+%.%d+%.%d+)', function(ip)
        if ip == '127.0.0.1' or ip == '0.0.0.0' then return ip end
        local a, b, c, d = ip:match('^(%d+)%.(%d+)%.(%d+)%.(%d+)$')
        a, b, c, d = tonumber(a), tonumber(b), tonumber(c), tonumber(d)
        if a and b and c and d and a <= 255 and b <= 255 and c <= 255 and d <= 255 then
            return '[redacted:ip]'
        end
        return ip
    end)
    return s
end

-- Values of settings that are secret, so that a script that builds a text out of one does not carry it out.
local SECRET_CONVARS = { 'sv_licenseKey', 'sv_tebexSecret', 'rcon_password', 'mysql_connection_string', 'steam_webApiKey' }

local function hideSecrets(s)
    s = maskLine(s)
    for _, name in ipairs(SECRET_CONVARS) do
        local value = GetConvar(name, '')
        if #value >= 8 and s:find(value, 1, true) then
            local plain = value:gsub('%p', '%%%0')
            s = s:gsub(plain, '[redacted:setting]')
        end
    end
    return s
end

-- A column or field that names a secret loses its text, whatever that looks like. `key` alone is also the key on a keyboard.
local function namesSecret(name, value)
    if type(name) ~= 'string' or type(value) ~= 'string' then return false end
    local low = name:lower()
    if low:find('password', 1, true) or low:find('webhook', 1, true) or low:find('secret', 1, true) then return value ~= '' end
    return #value >= 16 and (low:find('token', 1, true) or low:find('key', 1, true)) and true or false
end

-- ---- console ring buffer ----------------------------------------------------------------------------------

local ring, total, open = {}, 0, ''

local function pushLine(channel, line)
    total = total + 1
    ring[total] = ('[%s] %s'):format(tostring(channel or 'server'), maskLine(line))
    ring[total - MAX_LINES] = nil
end

if RegisterConsoleListener then
    RegisterConsoleListener(function(channel, message)
        open = open .. tostring(message or '')
        while true do
            local line, rest = open:match('^(.-)\n(.*)$')
            if not line then break end
            open = rest
            pushLine(channel, line)
        end
    end)
end

local function linesSince(cursor, tail)
    local first
    if cursor ~= nil then
        first = math.max(tonumber(cursor) + 1, total - MAX_LINES + 1)
    else
        local keep = math.max(1, math.min(tonumber(tail) or 80, MAX_LINES))
        first = math.max(1, total - keep + 1)
    end
    local out = {}
    for i = first, total do
        if ring[i] then out[#out + 1] = ring[i] end
    end
    return out
end

-- ---- safe helpers -----------------------------------------------------------------------------------------

local function decodeRequest()
    local raw = LoadResourceFile(NAME, REQUEST_FILE)
    if not raw or raw == '' then return nil end
    local ok, data = pcall(json.decode, raw)
    if not ok or type(data) ~= 'table' or type(data.id) ~= 'string' or data.id == '' then
        return nil
    end
    return data
end

local function writeAnswer(payload)
    local ok, encoded = pcall(json.encode, payload)
    if not ok then
        encoded = json.encode({ id = payload.id, ok = false, error = 'could not encode answer: ' .. tostring(encoded) })
    end
    SaveResourceFile(NAME, ANSWER_FILE, encoded, -1)
end

local function stripLeadingComments(sql)
    local s = tostring(sql or '')
    while true do
        local before = s
        s = s:gsub('^%s+', '')
        if s:sub(1, 2) == '--' then
            local nl = s:find('\n', 1, true)
            s = nl and s:sub(nl + 1) or ''
        elseif s:sub(1, 2) == '/*' then
            local stop = s:find('*/', 3, true)
            if not stop then return '' end
            s = s:sub(stop + 2)
        end
        if s == before then break end
    end
    return s
end

local function isReadOnlySql(query)
    local clean = stripLeadingComments(query)
    if clean == '' then return false, 'SQL query is empty' end
    local trimmed = clean:gsub(';%s*$', '')
    if trimmed:find(';', 1, true) then
        return false, 'multiple SQL statements are refused; run one read-only statement'
    end
    local head = (trimmed:match('^(%a+)') or ''):upper()
    if head ~= 'SELECT' and head ~= 'SHOW' and head ~= 'DESCRIBE' and head ~= 'DESC' and head ~= 'EXPLAIN' then
        return false, ('read-only SQL only (got %s); allowed: SELECT, SHOW, DESCRIBE, EXPLAIN'):format(head ~= '' and head or 'none')
    end
    return true
end

local function runSql(query, params)
    if GetResourceState('oxmysql') ~= 'started' then
        error('oxmysql is not started', 0)
    end
    return exports.oxmysql:query_async(query, params or {})
end

local function sanitizeValue(v)
    local t = type(v)
    if t == 'nil' or t == 'boolean' or t == 'number' then return v end
    if t == 'string' then return hideSecrets(v) end
    if t == 'table' then
        local out = {}
        for k, val in pairs(v) do
            if type(k) == 'string' or type(k) == 'number' then
                out[k] = namesSecret(k, val) and '[redacted]' or sanitizeValue(val)
            end
        end
        return out
    end
    return tostring(v)
end

-- Whether a console line speaks of this resource: `shop` is not `workshop`. The channel names it, too: `script:shop`.
local function namesResource(line, name)
    local from = 1
    while true do
        local a, b = line:find(name, from, true)
        if not a then return false end
        if not line:sub(a - 1, a - 1):find('[%w_%-]') and not line:sub(b + 1, b + 1):find('[%w_%-]') then return true end
        from = b + 1
    end
end

local function isProblem(line)
    local low = line:lower()
    for _, text in ipairs({ 'script error', 'failed to load', 'could not load', 'could not find', 'error loading', "couldn't", 'traceback' }) do
        if low:find(text, 1, true) then return true end
    end
    return false
end

-- Ends as soon as every resource runs and the console has been quiet for 0.7 seconds; `most` is the longest it waits.
local QUIET_MS = 700

local function waitUntilQuiet(names, most)
    local stop, last, quiet = GetGameTimer() + most, total, 0
    while GetGameTimer() < stop do
        Wait(50)
        local up = true
        for _, name in ipairs(names) do up = up and GetResourceState(name) == 'started' end
        quiet = (up and total == last) and quiet + 50 or 0
        last = total
        if quiet >= QUIET_MS then return true end
    end
    return false
end

local function isProtected(resName)
    return PROTECTED[tostring(resName or ''):lower()] == true
end

local function findDependents(targetSet)
    local out = {}
    local n = GetNumResources() or 0
    local changed = true
    while changed do
        changed = false
        for i = 0, n - 1 do
            local name = GetResourceByFindIndex(i)
            if name and not targetSet[name] and not isProtected(name) and GetResourceState(name) == 'started' then
                local hit = false
                -- FiveM strips the trailing 's' from `dependencies {}` at runtime -> 'dependencie'.
                for _, key in ipairs({ 'dependencie', 'dependency', 'dependencies' }) do
                    local count = GetNumResourceMetadata(name, key) or 0
                    for j = 0, count - 1 do
                        local dep = GetResourceMetadata(name, key, j)
                        if dep and targetSet[dep] then
                            hit = true
                            break
                        end
                    end
                    if hit then break end
                end
                if hit then
                    out[#out + 1] = name
                    targetSet[name] = true
                    changed = true
                end
            end
        end
    end
    return out
end

-- ---- client questions (staff-only) ------------------------------------------------------------------------

local waiting, serial = {}, 0

local function askClient(player, op, args, seconds)
    local id = tonumber(player)
    if not id or not GetPlayerName(id) then error(('no connected player %s'):format(tostring(player)), 0) end
    local ace = GetConvar('forge_mailbox_staff_ace', 'group.admin')
    if not IsPlayerAceAllowed(id, ace) then
        error(('player %d does not have staff permission (%s)'):format(id, ace), 0)
    end
    serial = serial + 1
    local qid, p = ('%d-%06x'):format(serial, math.random(0, 0xffffff)), promise.new()
    waiting[qid] = { player = id, promise = p }
    TriggerClientEvent('forge-mailbox:ask', id, qid, op, args or {})
    SetTimeout((seconds or 15) * 1000, function()
        if waiting[qid] then
            waiting[qid] = nil
            p:resolve({ failed = ('player %d did not answer within %d s'):format(id, seconds or 15) })
        end
    end)
    local r = Citizen.Await(p)
    if r.failed then error(r.failed, 0) end
    return r.value
end

RegisterNetEvent('forge-mailbox:answer', function(id, value, failed)
    local w = type(id) == 'string' and waiting[id]
    if not w or w.player ~= source then return end
    waiting[id] = nil
    w.promise:resolve({ value = value, failed = type(failed) == 'string' and failed or nil })
end)

AddEventHandler('playerDropped', function(reason)
    local src = source
    for id, w in pairs(waiting) do
        if w.player == src then
            waiting[id] = nil
            w.promise:resolve({ failed = ('player %d left: %s'):format(src, tostring(reason)) })
        end
    end
end)

-- ---- operations -------------------------------------------------------------------------------------------

local ops = {}

function ops.status()
    local stopped, spaced, started = {}, {}, 0
    local n = GetNumResources() or 0
    for i = 0, n - 1 do
        local name = GetResourceByFindIndex(i)
        if name then
            if GetResourceState(name) == 'started' then
                started = started + 1
                if name:find('%20', 1, true) or name:find('%s') then
                    spaced[#spaced + 1] = name
                end
            else
                stopped[#stopped + 1] = name
            end
        end
    end
    table.sort(spaced)
    local canRefresh = IsPrincipalAceAllowed('resource.' .. NAME, 'command.refresh')
    return {
        bridge = NAME,
        version = GetConvar('version', ''),
        slots = GetConvarInt('sv_maxClients', 30),
        players = #GetPlayers(),
        onesync = GetConvar('onesync', ''),
        started = started,
        not_started = stopped,
        spaced_resources = spaced,
        uptime = GetGameTimer() // 1000,
        can_refresh = canRefresh and true or false,
        empty_guard = true,
    }
end

function ops.players()
    local list = GetPlayers() or {}
    local ace = GetConvar('forge_mailbox_staff_ace', 'group.admin')
    local out = {}
    for _, sid in ipairs(list) do
        local id = tonumber(sid) or sid
        local ped = GetPlayerPed and GetPlayerPed(id) or 0
        local cx, cy, cz = 0.0, 0.0, 0.0
        if ped and ped ~= 0 and GetEntityCoords then
            local pos = GetEntityCoords(ped)
            if pos then cx, cy, cz = pos.x or 0.0, pos.y or 0.0, pos.z or 0.0 end
        end
        local bucket = GetPlayerRoutingBucket and (GetPlayerRoutingBucket(id) or 0) or 0
        local ping = GetPlayerPing and (GetPlayerPing(id) or 0) or 0
        local staff = IsPlayerAceAllowed and IsPlayerAceAllowed(id, ace) and true or false
        out[#out + 1] = {
            id = id,
            name = GetPlayerName and (GetPlayerName(id) or '') or '',
            ping = ping,
            coords = { cx, cy, cz },
            bucket = bucket,
            staff = staff,
        }
    end
    return { count = #out, players = out }
end

function ops.convar(args)
    local name = args.name
    if type(name) ~= 'string' or name == '' then error('convar requires non-empty args.name', 0) end
    if isSecretConvar(name) then
        error(('refusing access to secret convar %s'):format(name), 0)
    end
    if args.value == nil then
        return { name = name, value = GetConvar(name, ''), changed = false }
    end
    if STARTUP_CONVARS[name:lower()] then
        error(('refusing to change startup-only convar %s at runtime; edit server.cfg and restart'):format(name), 0)
    end
    local before = GetConvar(name, '')
    local val = tostring(args.value)
    local replicated = args.replicated and true or false
    if replicated and SetConvarReplicated then
        SetConvarReplicated(name, val)
    else
        SetConvar(name, val)
    end
    return {
        name = name,
        before = before,
        value = GetConvar(name, ''),
        replicated = replicated,
        changed = true,
    }
end

function ops.console(args)
    return { cursor = total, lines = linesSince(args.since, args.tail) }
end

function ops.lua(args)
    local code = args.code
    if type(code) ~= 'string' or code == '' then error('lua requires non-empty args.code', 0) end
    local captured = {}
    local env = setmetatable({
        sql = runSql,
        print = function(...)
            local parts = {}
            for i = 1, select('#', ...) do parts[i] = tostring(select(i, ...)) end
            local line = hideSecrets(table.concat(parts, '\t'))
            captured[#captured + 1] = line
            pushLine('script:' .. NAME, line)
        end,
    }, { __index = _G })
    local chunk, err = load(code, '=(mailbox)', 't', env)
    if not chunk then error(err, 0) end
    local res = table.pack(xpcall(chunk, debug.traceback))
    if not res[1] then error(hideSecrets(tostring(res[2])), 0) end
    return { value = sanitizeValue(res.n >= 2 and res[2] or nil), output = captured }
end

function ops.sql(args)
    local ok, why = isReadOnlySql(args.query)
    if not ok then error(why, 0) end
    local rows = runSql(args.query, args.params)
    return { rows = sanitizeValue(rows or {}) }
end

function ops.reload(args)
    -- A player may have joined during the transfer. Check immediately before any stop or refresh.
    if args.require_empty and #GetPlayers() > 0 then
        return { ok = false, skipped = true, errors = { 'A player joined before reload. Wait for an empty server.' } }
    end
    local list = args.resources
    if type(list) ~= 'table' or #list == 0 then error('reload requires a non-empty resources list', 0) end
    local targets, targetSet = {}, {}
    for _, name in ipairs(list) do
        if type(name) ~= 'string' or name == '' then error('resource name must be a non-empty string', 0) end
        if isProtected(name) then
            error(('refusing to restart protected resource %s'):format(name), 0)
        end
        if not targetSet[name] then
            targetSet[name] = true
            targets[#targets + 1] = name
        end
    end
    local doRefresh = args.refresh ~= false
    if doRefresh and not IsPrincipalAceAllowed('resource.' .. NAME, 'command.refresh') then
        error(('missing permission: add `add_ace resource.%s command.refresh allow` to server.cfg'):format(NAME), 0)
    end
    local extra = {}
    if type(args.dependents) == 'table' then
        for _, d in ipairs(args.dependents) do
            if type(d) == 'string' and d ~= '' and not targetSet[d] then
                if isProtected(d) then error(('refusing to restart protected dependent %s'):format(d), 0) end
                targetSet[d] = true
                extra[#extra + 1] = d
            end
        end
    end
    local startedBefore = {}
    local nRes = GetNumResources() or 0
    for i = 0, nRes - 1 do
        local name = GetResourceByFindIndex(i)
        if name and GetResourceState(name) == 'started' then
            startedBefore[#startedBefore + 1] = name
        end
    end
    for _, d in ipairs(findDependents(targetSet)) do
        extra[#extra + 1] = d
    end
    local before = total
    -- Stop dependents first, then targets
    for i = #extra, 1, -1 do StopResource(extra[i]) end
    for i = #targets, 1, -1 do StopResource(targets[i]) end
    if doRefresh then
        ExecuteCommand('refresh')
    end
    -- Start targets first, then dependents, then any previously started non-protected resource dropped by refresh
    local restarted, recovered, seenRestart = {}, {}, {}
    local function startOne(name)
        if seenRestart[name] then return end
        seenRestart[name] = true
        StartResource(name)
        restarted[#restarted + 1] = name
    end
    local function recoverDropped()
        if not doRefresh then return 0 end
        local count = 0
        for _, name in ipairs(startedBefore) do
            if not isProtected(name) and not seenRestart[name] then
                local st = GetResourceState(name)
                if st == 'stopped' or st == 'uninitialized' then
                    startOne(name)
                    recovered[#recovered + 1] = name
                    count = count + 1
                end
            end
        end
        return count
    end
    for _, name in ipairs(targets) do startOne(name) end
    for _, name in ipairs(extra) do startOne(name) end
    recoverDropped()
    local waitMs = math.max(0, math.min(tonumber(args.wait_ms) or 6000, 30000))
    local since = GetGameTimer()
    if waitMs > 0 then waitUntilQuiet(restarted, waitMs) end
    if recoverDropped() > 0 and waitMs > 0 then waitUntilQuiet(restarted, math.min(waitMs, 2000)) end
    local states, notStarted = {}, {}
    for _, name in ipairs(restarted) do
        local st = GetResourceState(name)
        states[name] = st
        if st ~= 'started' then notStarted[#notStarted + 1] = name end
    end
    local recent = linesSince(before, nil)
    -- An error of a resource nobody restarted is told, but is no reason to take the update back.
    local errors, elsewhere = {}, {}
    for _, line in ipairs(recent) do
        if isProblem(line) then
            local mine = false
            for _, name in ipairs(restarted) do mine = mine or namesResource(line:lower(), name:lower()) end
            local into = mine and errors or elsewhere
            into[#into + 1] = line
        end
    end
    if #notStarted > 0 and #errors == 0 then
        errors[1] = ('resource(s) did not reach started state: %s'):format(table.concat(notStarted, ', '))
    end
    return {
        ok = (#errors == 0 and #notStarted == 0),
        refreshed = doRefresh,
        restarted = restarted,
        recovered = recovered,
        states = states,
        not_started = notStarted,
        errors = errors,
        errors_elsewhere = #elsewhere > 0 and elsewhere or nil,
        waited_ms = GetGameTimer() - since,
        console = recent,
    }
end

function ops.client_lua(args)
    return askClient(args.player, 'lua', { code = args.code }, args.seconds or 15)
end

function ops.client_shot(args)
    return askClient(args.player, 'shot', args, args.seconds or 20)
end

-- ---- startup & poll loop ----------------------------------------------------------------------------------

-- Remember the request id found at startup so a restart never replays the previous command.
local initial = decodeRequest()
local lastId = initial and initial.id or nil

local function handle(req)
    local handler = ops[req.op]
    if not handler then
        writeAnswer({ id = req.id, ok = false, error = ('unknown op: %s'):format(tostring(req.op)) })
        return
    end
    local ok, res = xpcall(function() return handler(type(req.args) == 'table' and req.args or {}) end, debug.traceback)
    if ok then
        local out = { id = req.id, ok = true, result = res }
        if type(res) == 'table' and res.ok == false then out.ok = false end
        writeAnswer(out)
    else
        writeAnswer({ id = req.id, ok = false, error = hideSecrets(tostring(res)) })
    end
end

CreateThread(function()
    while true do
        Wait(POLL_MS)
        local req = decodeRequest()
        if req and req.id ~= lastId then
            lastId = req.id
            handle(req)
        end
    end
end)
