-- One loop reads the game. The page gets only what changed: standing still costs no message at all.
local FAST, RARE = 100, 10 -- ms per round; every tenth round also reads what changes slowly

local sent = {}
local changed ---@type table?
local hidden = false
local radio = false
local arranging = false

---@param key string
---@param value any false when there is nothing to show
local function set(key, value)
    if sent[key] == value then return end
    sent[key] = value
    changed = changed or {}
    changed[key] = value
end

---@param value number
---@param max number
---@return integer percent
local function percent(value, max)
    return max > 0 and math.floor(math.min(math.max(value / max, 0.0), 1.0) * 100 + 0.5) or 0
end

local function onScreen()
    return not (hidden or IsPauseMenuActive() or IsHudHidden() or IsScreenFadedOut() or IsPlayerSwitchInProgress())
end

-- ---- what is read ---------------------------------------------------------------------------------------------------

---@param vehicle integer
local function readFast(vehicle)
    local me = PlayerId()
    set('heading', math.floor(-GetGameplayCamRot(2).z + 0.5) % 360)
    set('talking', NetworkIsPlayerTalking(me) or MumbleIsPlayerTalking(me))

    if vehicle == 0 then return set('speed', false) end
    local speed, unit = Vehicle.speed(vehicle)
    set('speed', speed)
    set('unit', unit)
    set('gear', Vehicle.gear(vehicle))
    set('rpm', Vehicle.rpm(vehicle))
end

---@param ped integer
local function readBody(ped)
    -- A player dies at 100: that is the zero of the bar.
    set('health', IsPedDeadOrDying(ped, true) and 0 or percent(GetEntityHealth(ped) - 100, GetEntityMaxHealth(ped) - 100))
    set('armour', percent(GetPedArmour(ped), 100))
    set('air', IsPedSwimmingUnderWater(ped) and percent(GetPlayerUnderwaterTimeRemaining(PlayerId()), 10.0))
    for _, need in ipairs({ 'hunger', 'thirst', 'stress' }) do
        set(need, Needs[need] and percent(Needs[need], 100) or false)
    end

    set('id', GetPlayerServerId(PlayerId()))
    set('cash', Person.cash and math.floor(Person.cash) or false)
    set('bank', Person.bank and math.floor(Person.bank) or false)
    set('job', Person.job or false)
    set('grade', Person.grade or false)

    local range = LocalPlayer.state.proximity -- pma-voice
    set('range', range and range.index or false)
    set('radio', radio)
end

---@param ped integer
---@param vehicle integer
local function readRare(ped, vehicle)
    local coords = GetEntityCoords(ped)
    local street, crossing = GetStreetNameAtCoord(coords.x, coords.y, coords.z)
    set('street', GetStreetNameFromHashKey(street))
    set('crossing', crossing ~= 0 and GetStreetNameFromHashKey(crossing))
    set('area', GetLabelText(GetNameOfZone(coords.x, coords.y, coords.z)))
    if vehicle ~= 0 then
        set('fuel', Vehicle.fuel(vehicle))
        set('broken', Vehicle.broken(vehicle))
        set('unbelted', Vehicle.unbelted(vehicle))
    end

    Minimap.update(vehicle ~= 0)
    set('map', Minimap.box())
    set('edge', (1.0 - GetSafeZoneSize()) / 2)
end

CreateThread(function()
    while not Page.ready do Wait(100) end
    local round = 0
    while true do
        local visible = onScreen()
        set('visible', visible or arranging)
        if visible then
            local ped = PlayerPedId()
            local vehicle = GetVehiclePedIsIn(ped, false)
            readFast(vehicle)
            if round % 3 == 0 then readBody(ped) end
            if round == 0 then readRare(ped, vehicle) end
            round = (round + 1) % RARE
        end
        if changed then
            Page.send('hud', changed)
            changed = nil
        end
        Wait(visible and FAST or 500)
    end
end)

-- ---- events, commands, exports ----------------------------------------------------------------------------------------

Page.config = { show = Config.Show, currency = Config.Currency }

function Page.started()
    sent = {} -- a page that was loaded again knows nothing
end

AddEventHandler('pma-voice:radioActive', function(active)
    radio = active == true
end)

RegisterCommand('{{ident}}', function()
    if Page.open then return Page.hide() end
    arranging = Page.show({}, function() arranging = false end)
end, false)
TriggerEvent('chat:addSuggestion', '/{{ident}}', locale('help_settings'))

RegisterCommand('{{ident}}_hide', function()
    hidden = not hidden
end, false)
TriggerEvent('chat:addSuggestion', '/{{ident}}_hide', locale('help_hide'))

---For cutscenes and full-screen pages: exports['{{name}}']:show(false), later show(true).
---@param visible boolean
exports('show', function(visible)
    hidden = not visible
end)

local NEEDS = { hunger = true, thirst = true, stress = true }
local PERSON = { cash = 'number', bank = 'number', job = 'string', grade = 'string', belt = 'boolean' }

---For scripts the HUD does not know by itself. nil takes a value off the screen.
---@param key 'hunger'|'thirst'|'stress'|'cash'|'bank'|'job'|'grade'|'belt'
---@param value any needs in percent, money as a number, belt true or false
exports('set', function(key, value)
    if NEEDS[key] then
        Needs[key] = value and value + 0.0
    elseif PERSON[key] and (value == nil or type(value) == PERSON[key]) then
        Person[key] = value
    else
        error(('cannot show %s = %s'):format(key, tostring(value)), 2)
    end
end)
