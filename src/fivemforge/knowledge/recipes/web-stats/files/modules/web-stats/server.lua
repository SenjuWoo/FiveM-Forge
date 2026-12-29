-- GET http://<address>:30120/{{name}}/stats with the header x-token. It gives numbers only, and asking changes nothing.
local config <const> = Config.WebStats
local TOKEN <const> = '{{ident}}_stats_token'
local SAVE_MS <const> = 60000

local day ---@type string
local done = {} ---@type table<string, integer> today, by activity
local dirty, most = false, 0
local answer, asked = nil, 0 ---@type string?, integer

---@param back integer days ago
---@return string
local function date(back) return os.date('%Y-%m-%d', os.time() - back * 86400) --[[@as string]] end

---@param name string
---@return { done: table<string, integer>, most: integer }
local function read(name) return json.decode(GetResourceKvpString('stats:' .. name) or 'null') or { done = {}, most = 0 } end

local function save()
    if dirty then SetResourceKvp('stats:' .. day, json.encode({ done = done, most = most })) end
    dirty = false
end

---Begins a new page at midnight.
local function today()
    if day == date(0) then return end
    if day then save() end
    day = date(0)
    local page = read(day)
    done, most = page.done, page.most
    DeleteResourceKvp('stats:' .. date(config.days))
end

Activity.on(function(_, kind, amount)
    today()
    done[kind] = (done[kind] or 0) + amount
    dirty = true
end)

---@return string
local function numbers()
    today()
    local duty, before = {}, {}
    for _, job in ipairs(config.jobs) do duty[job] = Framework.onDuty(job) end
    for back = 1, config.days - 1 do
        local page = read(date(back))
        if next(page.done) or page.most > 0 then before[date(back)] = page end
    end
    return json.encode({
        players = #GetPlayers(), slots = GetConvarInt('sv_maxclients', 48), minutes = GetGameTimer() // 60000, duty = duty,
        today = { done = done, most = most }, before = before, treasury = Economy and Economy.pot() or nil,
    })
end

---@param response table
---@param status integer
---@param body string
local function send(response, status, body)
    response.writeHead(status, { ['Content-Type'] = 'application/json', ['Cache-Control'] = 'no-store' })
    response.send(body)
end

---@param headers table<string, string>
---@return string?
local function tokenOf(headers)
    for name, value in pairs(headers) do
        if name:lower() == 'x-token' then return value end
    end
end

SetHttpHandler(function(request, response)
    local token = GetConvar(TOKEN, '')
    if request.path ~= config.path then return send(response, 404, '{"error":"not found"}') end
    if token == '' or tokenOf(request.headers) ~= token then return send(response, 403, '{"error":"token"}') end
    if not answer or GetGameTimer() - asked > config.fresh * 1000 then answer, asked = numbers(), GetGameTimer() end
    send(response, 200, answer)
end)

CreateThread(function()
    if GetConvar(TOKEN, '') == '' then print(('^3web-stats answers nobody yet: put  set %s "<a long word>"  into server.cfg^7'):format(TOKEN)) end
    while true do
        today()
        local now = #GetPlayers()
        if now > most then most, dirty = now, true end
        Wait(SAVE_MS)
        save()
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then save() end
end)
