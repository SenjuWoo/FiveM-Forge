-- The machines: puts them into the world around the player, shows the page on their screens, and sits the player down to play.
-- The screens are the ones the casino of the game uses itself: a script gives them a name and draws on them.
local SCREEN = 'https://cfx-nui-{{name}}/web/index.html?screen=%s'
local WIDE <const>, HIGH <const> = 1024, 800 -- pixels of a screen: the shape of the glass
local ANIM <const> = 'anim_casino_a@amb@casino@games@arcadecabinet@maleright'

---@class Machine
---@field id integer
---@field coords vector4
---@field machine string
---@field game string
---@field player string? who plays there

local machines = {} ---@type table<integer, Machine>
local props = {} ---@type table<integer, integer[]> the body and the glass of every machine that stands near
local screens = {} ---@type table<string, { dui: integer, txd: string, target: string, model: integer, game: string, told: string? }>
local seat ---@type integer? the machine this player sits at
local camera ---@type integer?

-- Bodies -------------------------------------------------------------------------------------------------------------------

---@param model integer
---@return boolean
local function load(model)
    RequestModel(model)
    local till = GetGameTimer() + 5000
    while not HasModelLoaded(model) do
        if GetGameTimer() > till then return false end
        Wait(20)
    end
    return true
end

---@param one Machine
local function build(one)
    local kind, made = Config.Machines[one.machine], {}
    props[one.id] = made
    for i, model in ipairs({ kind.body, kind.glass }) do
        if load(model) and machines[one.id] == one then
            made[i] = CreateObjectNoOffset(model, one.coords.x, one.coords.y, one.coords.z, false, false, false)
            SetEntityHeading(made[i], one.coords.w)
            FreezeEntityPosition(made[i], true)
        end
        SetModelAsNoLongerNeeded(model)
    end
end

---@param id integer
local function clear(id)
    for _, prop in pairs(props[id] or {}) do DeleteEntity(prop) end
    props[id] = nil
end

-- Screens ------------------------------------------------------------------------------------------------------------------

---@param one Machine
local function light(one)
    local kind = Config.Machines[one.machine]
    if not IsNamedRendertargetRegistered(kind.target) then RegisterNamedRendertarget(kind.target, false) end
    if not IsNamedRendertargetLinked(kind.glass) then LinkNamedRendertarget(kind.glass) end
    local dui = CreateDui(SCREEN:format(one.game), WIDE, HIGH)
    local txd = ('{{name}}_%s_%d'):format(one.machine, GetGameTimer())
    CreateRuntimeTextureFromDuiHandle(CreateRuntimeTxd(txd), 'screen', GetDuiHandle(dui))
    screens[one.machine] = { dui = dui, txd = txd, target = kind.target, model = kind.glass, game = one.game }
end

---@param colour string
local function dark(colour)
    local screen = screens[colour]
    if not screen then return end
    screens[colour] = nil
    DestroyDui(screen.dui)
    if IsNamedRendertargetRegistered(screen.target) then ReleaseNamedRendertarget(screen.target) end
end

---Tells the page on a machine who is playing there.
---@param one Machine
local function tell(one)
    local screen = screens[one.machine]
    local name = one.player or ''
    if not screen or screen.told == name or not IsDuiAvailable(screen.dui) then return end
    screen.told = name
    SendDuiMessage(screen.dui, json.encode({ action = 'playing', data = { name = one.player } }))
    CreateThread(function() -- after a round the list may have changed
        local answer = Ask('home', { game = one.game })
        if answer.board and screens[one.machine] == screen then SendDuiMessage(screen.dui, json.encode({ action = 'board', data = answer.board })) end
    end)
end

local function draw()
    for _, screen in pairs(screens) do
        SetTextRenderId(GetNamedRendertargetRenderId(screen.target))
        SetScriptGfxDrawOrder(4)
        SetScriptGfxDrawBehindPausemenu(true)
        DrawSprite(screen.txd, 'screen', 0.5, 0.5, 1.0, 1.0, 0.0, 255, 255, 255, 255)
        SetTextRenderId(GetDefaultScriptRendertargetRenderId())
    end
end

-- Playing ------------------------------------------------------------------------------------------------------------------

---@param text string
local function hint(text)
    BeginTextCommandDisplayHelp('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandDisplayHelp(0, false, true, -1)
end

local function standUp()
    if not seat then return end
    seat = nil
    TriggerServerEvent('{{name}}:left')
    if camera then
        RenderScriptCams(false, true, 500, true, false)
        DestroyCam(camera, false)
        camera = nil
    end
    StopAnimTask(PlayerPedId(), ANIM, 'playidle', 2.0)
end

---@param one Machine
local function sitDown(one)
    local answer = Ask('sit', { machine = one.id })
    if answer.problem or Page.open then
        if not answer.problem then TriggerServerEvent('{{name}}:left') end
        return hint(locale(answer.problem or 'no_answer', answer.name))
    end

    local ped, body = PlayerPedId(), props[one.id] and props[one.id][1]
    seat = one.id
    if body then
        local stand, eye = GetOffsetFromEntityInWorldCoords(body, 0.0, -0.75, 0.0), GetOffsetFromEntityInWorldCoords(body, 0.45, -1.1, 1.55)
        TaskGoStraightToCoord(ped, stand.x, stand.y, stand.z, 1.0, 1500, one.coords.w, 0.1)
        camera = CreateCamWithParams('DEFAULT_SCRIPTED_CAMERA', eye.x, eye.y, eye.z, 0.0, 0.0, 0.0, 50.0, false, 2)
        local at = GetOffsetFromEntityInWorldCoords(body, 0.0, -0.05, 1.2)
        PointCamAtCoord(camera, at.x, at.y, at.z)
        RenderScriptCams(true, true, 700, true, false)
    end
    Page.show({ game = one.game }, standUp)

    RequestAnimDict(ANIM)
    local till = GetGameTimer() + 3000
    while not HasAnimDictLoaded(ANIM) and GetGameTimer() < till do Wait(50) end
    if seat == one.id then TaskPlayAnim(ped, ANIM, 'playidle', 4.0, 4.0, -1, 1, 0.0, false, false, false) end
    RemoveAnimDict(ANIM)
end

-- What stands where comes from the server ------------------------------------------------------------------------------------

RegisterNetEvent('{{name}}:machines', function(list)
    local fresh = {}
    for _, one in ipairs(list) do
        one.coords = vector4(one.x, one.y, one.z, one.w)
        fresh[one.id] = one
    end
    machines = fresh
    for id in pairs(props) do clear(id) end
end)

RegisterNetEvent('{{name}}:taken', function(id, name)
    if machines[id] then machines[id].player = name end
end)

Page.started = function() TriggerServerEvent('{{name}}:machines') end

---The machine that is nearest, and what is close enough to stand and to light up.
---@return Machine? near
---@return number distance
local function look()
    local here = GetEntityCoords(PlayerPedId())
    local near, least = nil, math.huge
    local wanted = {} ---@type table<string, { one: Machine, distance: number }> of each kind the nearest one
    for id, one in pairs(machines) do
        local distance = #(here - one.coords.xyz)
        if distance < Config.Distance.stand and not props[id] then build(one)
        elseif distance > Config.Distance.stand + 10.0 and props[id] then clear(id) end
        if distance < least then near, least = one, distance end
        if distance < Config.Distance.light and (not wanted[one.machine] or distance < wanted[one.machine].distance) then wanted[one.machine] = { one = one, distance = distance } end
    end

    for colour, screen in pairs(screens) do
        if not wanted[colour] or wanted[colour].one.game ~= screen.game then dark(colour) end
    end
    for colour, found in pairs(wanted) do
        if not screens[colour] then light(found.one) end
        tell(found.one)
    end
    return near, least
end

CreateThread(function()
    while true do
        local near, distance = look()
        local till = GetGameTimer() + 500
        if not next(screens) then Wait(500) end
        while next(screens) and GetGameTimer() < till do
            draw()
            if near and distance < Config.Distance.play and not Page.open and not IsPedInAnyVehicle(PlayerPedId(), false) then
                hint(near.player and locale('taken', near.player) or locale('help', locale(near.game)))
                if not near.player and IsControlJustPressed(0, 38) then
                    CreateThread(function() sitDown(near) end)
                    till = 0
                end
            end
            Wait(0)
        end
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for id in pairs(props) do clear(id) end
    for colour in pairs(screens) do dark(colour) end
    if camera then RenderScriptCams(false, false, 0, true, false) end
end)
