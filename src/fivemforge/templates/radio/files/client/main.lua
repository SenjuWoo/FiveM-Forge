-- Works out what this player hears and hands the page one list: what plays, how loud, and from which side.
local STATE = '{{ident}}'
local VOLUME = 'volume'

local stations = {} ---@type table<string, { index: integer, label: string, url: string }>
for index, station in ipairs(Config.Stations) do
    stations[station.id] = { index = index, label = station.label, url = station.url or ('music/' .. station.file) }
end

local speakers = GlobalState[STATE] or {} ---@type table<string, { station: string, since: integer }>
local near = {} ---@type integer[] vehicles within reach whose radio is on
local volume = (GetResourceKvpInt(VOLUME) + 100) / 100 -- stored as the difference to 100, so an empty store is full volume

local tuned ---@type string? the station of the vehicle the player sits in
local riding = false

AddStateBagChangeHandler(STATE, 'global', function(_, _, value) speakers = value or {} end)

---@param text string
local function notify(text)
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandThefeedPostTicker(false, false)
end

---The client that owns a vehicle can write its state, so nothing in it is taken as given.
---@param vehicle integer
---@return { station: string, since: integer }?
local function radioOf(vehicle)
    local radio = DoesEntityExist(vehicle) and Entity(vehicle).state[STATE]
    if type(radio) == 'table' and stations[radio.station] and math.type(radio.since) == 'integer' then return radio end
end

---While our station plays, the game's own radio is off and cannot be turned on.
---@param vehicle integer 0 when the player sits in none
---@param station string?
local function tune(vehicle, station)
    if tuned == station then return end

    tuned = station
    SetUserRadioControlEnabled(station == nil)
    if station then SetVehRadioStation(vehicle, 'OFF') end
    if vehicle ~= 0 then notify(station and locale('on', stations[station].label) or locale('off')) end
end

---@return { id: string, url: string, since: integer, gain: number, pan: number }[]
local function audible()
    local list = {}
    local ped = PlayerPedId()
    local here = GetEntityCoords(ped)
    local angle = math.rad(GetGameplayCamRot(2).z)
    local right = vector3(math.cos(angle), math.sin(angle), 0.0)
    local own = IsPauseMenuActive() and 0.0 or volume

    local function add(id, radio, gain, away, reach)
        local distance = #away
        if distance >= reach or volume == 0 then return end

        local pan = (away.x * right.x + away.y * right.y) / math.max(distance, 2.0) * 0.8
        gain = gain * (1.0 - distance / reach) ^ 2 * own
        list[#list + 1] = {
            id = id,
            url = stations[radio.station].url,
            since = radio.since,
            gain = math.floor(gain * 100 + 0.5) / 100, -- two digits, so standing still sends nothing
            pan = math.floor(pan * 20 + 0.5) / 20,
        }
    end

    for name, radio in pairs(speakers) do
        local speaker = Config.Speakers[name]
        add('speaker:' .. name, radio, speaker.volume, speaker.coords - here, speaker.distance)
    end

    local mine = GetVehiclePedIsIn(ped, false)
    riding = mine ~= 0
    local radio = riding and radioOf(mine) or nil
    if radio then add('vehicle:' .. mine, radio, Config.Vehicle.volume, vector3(0.0, 0.0, 0.0), 1.0) end
    tune(mine, radio and radio.station)

    for _, vehicle in ipairs(near) do
        local other = vehicle ~= mine and radioOf(vehicle)
        if other then
            add('vehicle:' .. vehicle, other, Config.Vehicle.volume * Config.Vehicle.outside, GetEntityCoords(vehicle) - here, Config.Vehicle.distance)
        end
    end

    table.sort(list, function(a, b) return a.id < b.id end)
    return list
end

CreateThread(function()
    while true do
        local here = GetEntityCoords(PlayerPedId())
        local found = {}
        for _, vehicle in ipairs(GetGamePool('CVehicle')) do
            if #(GetEntityCoords(vehicle) - here) < Config.Vehicle.distance + 30.0 and radioOf(vehicle) then found[#found + 1] = vehicle end
        end
        near = found
        Wait(1000)
    end
end)

CreateThread(function()
    local last = '[]'
    while true do
        local list = audible()
        local text = json.encode(list)
        if text ~= last then
            last = text
            SendNUIMessage({ action = 'mix', data = { now = GetCloudTimeAsInt(), list = list } })
        end
        Wait(#list > 0 and 100 or riding and 300 or 1000)
    end
end)

RegisterCommand('{{ident}}_next', function()
    local ped = PlayerPedId()
    local vehicle = GetVehiclePedIsIn(ped, false)
    if vehicle == 0 or GetPedInVehicleSeat(vehicle, -1) ~= ped then return end

    local following = Config.Stations[(tuned and stations[tuned].index or 0) + 1]
    TriggerServerEvent('{{name}}:station', following and following.id or false)
end, false)
RegisterKeyMapping('{{ident}}_next', locale('key_name'), 'keyboard', Config.Key)

RegisterCommand('{{ident}}_volume', function(_, args)
    local percent = tonumber(args[1])
    if percent then
        percent = math.floor(math.min(100, math.max(0, percent)))
        SetResourceKvpInt(VOLUME, percent - 100)
        volume = percent / 100
    end
    notify(locale('volume', math.floor(volume * 100 + 0.5)))
end, false)
TriggerEvent('chat:addSuggestion', '/{{ident}}_volume', locale('volume_help'), { { name = '%', help = locale('volume_value') } })

RegisterNUICallback('failed', function(data, cb)
    print(('^3%s does not play: %s^7'):format(data.url, data.reason))
    cb({})
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    if tuned then SetUserRadioControlEnabled(true) end
    TriggerEvent('chat:removeSuggestion', '/{{ident}}_volume')
end)
