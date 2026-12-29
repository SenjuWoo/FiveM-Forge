-- Signs in the world: a page drawn on a flat piece, made when somebody is near and destroyed when nobody is.
local PAGE <const> = 'https://cfx-nui-{{name}}/web/index.html?screen=%s'

---@class Hung where a sign hangs: its middle, the way it faces, and its corners as a reader sees them
---@field at vector3
---@field face vector3
---@field left vector3 top left
---@field right vector3 top right
---@field lowLeft vector3
---@field lowRight vector3

local hung = {} ---@type table<string, Hung>
local lit = {} ---@type table<string, { dui: integer, txd: string, ready: boolean? }>

---@param sign table
---@param coords vector4
---@return Hung
local function hang(sign, coords)
    local turn, at = math.rad(coords.w), coords.xyz
    local across, up = vector3(-math.cos(turn), -math.sin(turn), 0.0) * (sign.width / 2), vector3(0.0, 0.0, sign.height / 2)
    return {
        at = at,
        face = vector3(-math.sin(turn), math.cos(turn), 0.0),
        left = at - across + up,
        right = at + across + up,
        lowLeft = at - across - up,
        lowRight = at + across - up,
    }
end

for id, sign in pairs(Config.Signs) do hung[id] = hang(sign, sign.coords) end

-- What stands on it ---------------------------------------------------------------------------------------------------------

---The sign of the config with what a script has changed since.
---@param id string
---@param changed table?
---@return table
local function content(id, changed)
    local shown = {}
    for key, value in pairs(Config.Signs[id]) do shown[key] = value end
    for key, value in pairs(changed or {}) do shown[key] = value end
    shown.coords = nil
    return shown
end

for id in pairs(Config.Signs) do
    AddStateBagChangeHandler('{{name}}:' .. id, 'global', function(_, _, changed)
        if lit[id] and lit[id].ready then SendDuiMessage(lit[id].dui, json.encode({ action = 'show', data = content(id, changed) })) end
    end)
end

-- The page of a sign listens now and asks what to show.
RegisterNUICallback('sign', function(data, cb)
    local id = data.id
    if not Config.Signs[id] then return cb({}) end
    if lit[id] then lit[id].ready = true end
    cb(content(id, GlobalState['{{name}}:' .. id]))
end)

-- Drawing -------------------------------------------------------------------------------------------------------------------

---@param id string
local function light(id)
    local sign = Config.Signs[id]
    local dots = Config.Sharp / math.max(sign.width, sign.height) -- pixels of a metre
    local dui = CreateDui(PAGE:format(id), math.floor(sign.width * dots), math.floor(sign.height * dots))
    local txd = ('{{name}}_%s_%d'):format(id, GetGameTimer())
    CreateRuntimeTextureFromDuiHandle(CreateRuntimeTxd(txd), 'sign', GetDuiHandle(dui))
    lit[id] = { dui = dui, txd = txd }
end

---@param id string
local function dark(id)
    if lit[id] then DestroyDui(lit[id].dui) end
    lit[id] = nil
end

-- Every triangle is drawn both ways round, because the game leaves out the one that is seen from behind.

---@param txd string
---@param shade integer
---@param a vector3
---@param b vector3
---@param c vector3
---@param u number[] across the picture for a, b and c
---@param v number[] down the picture
local function page(txd, shade, a, b, c, u, v)
    DrawTexturedPoly(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z, shade, shade, shade, 255, txd, 'sign', u[1], v[1], 1.0, u[2], v[2], 1.0, u[3], v[3], 1.0)
    DrawTexturedPoly(c.x, c.y, c.z, b.x, b.y, b.z, a.x, a.y, a.z, shade, shade, shade, 255, txd, 'sign', u[3], v[3], 1.0, u[2], v[2], 1.0, u[1], v[1], 1.0)
end

---@param a vector3
---@param b vector3
---@param c vector3
local function plain(a, b, c)
    DrawPoly(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z, 24, 24, 24, 255)
    DrawPoly(c.x, c.y, c.z, b.x, b.y, b.z, a.x, a.y, a.z, 24, 24, 24, 255)
end

local LOW <const> = { u = { 0.0, 0.0, 1.0 }, v = { 0.0, 1.0, 1.0 } } -- top left, low left, low right
local HIGH <const> = { u = { 0.0, 1.0, 1.0 }, v = { 0.0, 1.0, 0.0 } } -- top left, low right, top right

---@param eye vector3
---@param shade integer
local function draw(eye, shade)
    for id, sign in pairs(lit) do
        local one = hung[id]
        local toEye = eye - one.at
        if not sign.ready then -- the page is still loading: nothing is better than a black piece
        elseif toEye.x * one.face.x + toEye.y * one.face.y > 0 then
            page(sign.txd, shade, one.left, one.lowLeft, one.lowRight, LOW.u, LOW.v)
            page(sign.txd, shade, one.left, one.lowRight, one.right, HIGH.u, HIGH.v)
        else
            plain(one.left, one.lowLeft, one.lowRight)
            plain(one.left, one.lowRight, one.right)
        end
    end
end

---Lights the nearest signs and puts out the others.
local function look()
    local here, near = GetEntityCoords(PlayerPedId()), {}
    for id, one in pairs(hung) do
        local distance = #(here - one.at)
        if distance < Config.Distance + (lit[id] and 8.0 or 0.0) then near[#near + 1] = { id = id, distance = distance } end
    end
    table.sort(near, function(a, b) return a.distance < b.distance end)

    local wanted = {}
    for i = 1, math.min(#near, Config.Most) do wanted[near[i].id] = true end
    for id in pairs(hung) do
        if lit[id] and not wanted[id] then dark(id) end
        if wanted[id] and not lit[id] then light(id) end
    end
end

CreateThread(function()
    while true do
        look()
        local till, hour = GetGameTimer() + 500, GetClockHours()
        local shade = (hour >= 21 or hour < 6) and Config.Night or 255
        if not next(lit) then Wait(500) end
        while next(lit) and GetGameTimer() < till do
            draw(GetFinalRenderedCamCoord(), shade)
            Wait(0)
        end
    end
end)

if Config.Place then
    RegisterCommand('{{ident}}_here', function(_, args)
        local id = args[1]
        local sign = Config.Signs[id]
        if not sign then return print('Which sign? /{{ident}}_here <id>, with an id of config/sign.lua') end

        local eye, turn = GetFinalRenderedCamCoord(), GetFinalRenderedCamRot(2)
        local pitch, yaw = math.rad(turn.x), math.rad(turn.z)
        local far = eye + vector3(-math.sin(yaw) * math.cos(pitch), math.cos(yaw) * math.cos(pitch), math.sin(pitch)) * 30.0
        local ray = StartExpensiveSynchronousShapeTestLosProbe(eye.x, eye.y, eye.z, far.x, far.y, far.z, 1, PlayerPedId(), 4)
        local _, hit, at, normal = GetShapeTestResult(ray)
        if hit ~= 1 and hit ~= true or math.abs(normal.z) > 0.7 then return print('Look at a wall, at most 30 metres away.') end

        at = at + normal * 0.04 -- off the wall, or the two flicker into each other
        local coords = vector4(at.x, at.y, at.z, math.deg(math.atan(-normal.x, normal.y)) % 360)
        hung[id] = hang(sign, coords)
        print(('%s: coords = vector4(%.2f, %.2f, %.2f, %.1f)'):format(id, coords.x, coords.y, coords.z, coords.w))
    end, false)
end

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for id in pairs(hung) do dark(id) end
end)
