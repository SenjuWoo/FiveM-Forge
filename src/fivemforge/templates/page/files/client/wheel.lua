-- Opens the wheel and carries out what was picked. Other client scripts can show one of their own and wait for the answer:
--   local pick = exports['{{name}}']:open({ { label = 'Blista', icon = 'car', value = 1 }, { label = 'Asea', icon = 'car', value = 2 } })
local answer ---@type promise? of a wheel another script asked for
local open = {} ---@type table<integer, WheelItem> the fields on screen by their number

---Numbers the fields and leaves out what `show` hides: functions cannot be sent to a page.
---@param items WheelItem[]
---@param ped integer
---@return table[]
local function fields(items, ped)
    local out = {}
    for _, item in ipairs(items) do
        if not item.show or item.show(ped) then
            open[#open + 1] = item
            out[#out + 1] = { id = #open, label = item.label, icon = item.icon, text = item.text, disabled = item.disabled, items = item.items and fields(item.items, ped) }
        end
    end
    return out
end

---The right stick of a controller points at a field.
local function stick()
    local sent
    while Page.open do
        if not IsUsingKeyboard(2) then
            local x, y = GetDisabledControlNormal(2, 220), GetDisabledControlNormal(2, 221) -- right stick
            local angle = x * x + y * y > 0.3 and math.floor(math.deg(math.atan(x, -y)) % 360 + 0.5) or nil
            if angle ~= sent then
                sent = angle
                if angle then Page.send('point', angle) end
            end
        end
        Wait(0)
    end
end

---@param items WheelItem[]
---@param key string? the key that is held: letting go picks
---@param hidden fun()?
---@return boolean
local function show(items, key, hidden)
    if Page.open then return false end
    open = {}
    local list = fields(items, PlayerPedId())
    if not list[1] or not Page.show({ items = list, key = key }, hidden) then return false end
    SetCursorLocation(0.5, 0.5)
    CreateThread(stick)
    return true
end

RegisterCommand('{{ident}}', function()
    if Page.open then return Page.hide() end
    show(Config.Wheel, Config.Key)
end, false)
RegisterKeyMapping('{{ident}}', locale('key_name'), 'keyboard', Config.Key)

RegisterNUICallback('pick', function(data, cb)
    cb({})
    local item = open[data.id]
    if not item or item.items or item.disabled then return end

    local mine = answer
    answer = nil
    Page.hide()
    if mine then return mine:resolve(item.value == nil and data.id or item.value) end
    if item.command then ExecuteCommand(item.command) end
    if item.event then TriggerEvent(item.event, item.args) end
    if item.server then TriggerServerEvent(item.server, item.args) end
end)

---@param items WheelItem[] with `value` instead of an action
---@return any value of the picked field, nil when the player closed the wheel
exports('open', function(items)
    if answer then return nil end
    local mine = promise.new()
    local shown = show(items, nil, function()
        if answer == mine then
            answer = nil
            mine:resolve(nil)
        end
    end)
    if not shown then return nil end
    answer = mine
    return Citizen.Await(mine)
end)

-- What the fields of config/wheel.lua do -----------------------------------------------------------------------------------

AddEventHandler('{{name}}:map', function()
    ActivateFrontendMenu(joaat('FE_MENU_VERSION_MP_PAUSE'), false, -1)
end)

AddEventHandler('{{name}}:noWaypoint', function()
    SetWaypointOff()
end)

AddEventHandler('{{name}}:engine', function()
    local vehicle = GetVehiclePedIsIn(PlayerPedId(), false)
    if vehicle ~= 0 then SetVehicleEngineOn(vehicle, not GetIsVehicleEngineRunning(vehicle), false, true) end
end)

AddEventHandler('{{name}}:doorLock', function()
    local vehicle = GetVehiclePedIsIn(PlayerPedId(), false)
    if vehicle ~= 0 then SetVehicleDoorsLocked(vehicle, GetVehicleDoorLockStatus(vehicle) == 2 and 1 or 2) end
end)

AddEventHandler('{{name}}:doors', function()
    local vehicle = GetVehiclePedIsIn(PlayerPedId(), false)
    if vehicle == 0 then return end
    local shut = GetVehicleDoorAngleRatio(vehicle, 0) < 0.1
    for door = 0, GetNumberOfVehicleDoors(vehicle) - 1 do
        if shut then SetVehicleDoorOpen(vehicle, door, false, false) else SetVehicleDoorShut(vehicle, door, false) end
    end
end)

AddEventHandler('{{name}}:lights', function()
    local vehicle = GetVehiclePedIsIn(PlayerPedId(), false)
    if vehicle == 0 then return end
    local _, on = GetVehicleLightsState(vehicle)
    SetVehicleLights(vehicle, on == 1 and 1 or 2)
end)

local GESTURES = { -- name: animation dictionary, animation, flag (49: upper body, until stopped; 48: upper body, once)
    wave = { 'friends@frj@ig_1', 'wave_a', 48 },
    clap = { 'amb@world_human_cheering@male_a', 'base', 49 },
    shrug = { 'gestures@m@standing@casual', 'gesture_shrug_hard', 48 },
    salute = { 'anim@mp_player_intincarsalutestd@ds@', 'idle_a', 49 },
    hands = { 'missminuteman_1ig_2', 'handsup_base', 49 },
}

AddEventHandler('{{name}}:gesture', function(name)
    local gesture = GESTURES[name]
    if not gesture then return end
    RequestAnimDict(gesture[1])
    local till = GetGameTimer() + 2000
    while not HasAnimDictLoaded(gesture[1]) do
        if GetGameTimer() > till then return end
        Wait(20)
    end
    TaskPlayAnim(PlayerPedId(), gesture[1], gesture[2], 4.0, 4.0, -1, gesture[3], 0.0, false, false, false)
    RemoveAnimDict(gesture[1])
end)

AddEventHandler('{{name}}:stop', function()
    ClearPedTasks(PlayerPedId())
end)
