-- A car whose natives keep what they are told, so that the frameworks' own property functions can read it and dress it again.
-- BOOL natives answer 1 or false, as in the game's Lua.
cache = { playerId = 0 }
lib, xLib = {}, {}
QBCore = {
    Functions = { GetPlate = function() return Car.plate:match('^%s*(.-)%s*$') end },
    Shared = { Round = function(value) return math.floor(value * 10 + 0.5) / 10 end },
}

local function bool(value) return value and value ~= 0 and 1 or false end
local function yes(value) return value ~= nil and value ~= false and value ~= 0 end
local TOGGLES = { [17] = true, [18] = true, [19] = true, [20] = true, [21] = true, [22] = true }

---The values of a car that just spawned, with extras 1 to 12 switched on. A model has either liveries in its textures (`painted`)
---or liveries as parts of tuning slot 48; the game ignores a number for the kind it does not have.
function NewCar(model, painted)
    local car = {
        model = model, painted = painted, plate = '46EEK572', numbers = {}, mods = {}, toggles = {}, variation = {}, extras = {},
        burst = {}, off = {}, windows = {}, doors = {}, wheelHealth = { [0] = 1000.0, 1000.0, 1000.0, 1000.0 }, canBurst = true, drift = false,
        neon = { false, false, false, false }, neonColour = { 255, 0, 255 }, smoke = { 255, 255, 255 },
        colours = { 1, 1 }, extra = { 0, 0 }, paint = { 0, 0 }, livery = -1, roofLivery = -1,
    }
    for id = 1, 12 do car.extras[id] = true end
    return car
end

for name, default in pairs({
    NumberPlateTextIndex = 0, BodyHealth = 1000.0, EngineHealth = 1000.0, PetrolTankHealth = 1000.0, FuelLevel = 65.0, OilLevel = 5.0, DirtLevel = 0.0,
    WheelType = 0, WheelSize = 0.0, WheelWidth = 0.0, WindowTint = -1, XenonLightsColor = 255, EnveffScale = 0.0, DoorLockStatus = 1,
    InteriorColor = 0, DashboardColor = 0,
}) do
    _G['GetVehicle' .. name] = function() return Car.numbers[name] or default end
    _G['SetVehicle' .. name] = function(_, value) Car.numbers[name] = value end
end
GetVehicleInteriorColour, SetVehicleInteriorColour = GetVehicleInteriorColor, SetVehicleInteriorColor
GetVehicleDashboardColour, SetVehicleDashboardColour = GetVehicleDashboardColor, SetVehicleDashboardColor

function DoesEntityExist() return 1 end
function GetEntityModel() return Car.model end
function GetGameBuildNumber() return 3258 end
function IsVehicleModLoadDone() return 1 end
function SetVehicleModKit() end
function NetworkGetEntityIsNetworked() return false end
function GetVehicleNumberPlateText() return Car.plate end
function SetVehicleNumberPlateText(_, plate) Car.plate = plate end
function GetVehicleColours() return Car.colours[1], Car.colours[2] end
function SetVehicleColours(_, a, b) Car.colours = { type(a) == 'number' and a or Car.colours[1], b } end
function GetVehicleExtraColours() return Car.extra[1], Car.extra[2] end
function SetVehicleExtraColours(_, a, b) Car.extra = { a, b } end
function GetVehicleModColor_1() return Car.paint[1], 0, 0 end
function GetVehicleModColor_2() return Car.paint[2], 0 end
function SetVehicleModColor_1(_, paint) Car.paint[1] = paint end
function SetVehicleModColor_2(_, paint) Car.paint[2] = paint end
for i, name in ipairs({ 'Primary', 'Secondary' }) do
    _G['GetIsVehicle' .. name .. 'ColourCustom'] = function() return bool(Car['custom' .. i]) end
    _G['GetVehicleCustom' .. name .. 'Colour'] = function() return table.unpack(Car['custom' .. i]) end
    _G['SetVehicleCustom' .. name .. 'Colour'] = function(_, r, g, b) Car['custom' .. i] = { r, g, b } end
    _G['ClearVehicleCustom' .. name .. 'Colour'] = function() Car['custom' .. i] = nil end
end
function GetVehicleXenonLightsCustomColor() if Car.xenon then return 1, table.unpack(Car.xenon) end return false, 0, 0, 0 end
function SetVehicleXenonLightsCustomColor(_, r, g, b) Car.xenon = { r, g, b } end
function ClearVehicleXenonLightsCustomColor() Car.xenon = nil end
function GetDriftTyresEnabled() return bool(Car.drift) end
function SetDriftTyresEnabled(_, on) Car.drift = yes(on) end
function GetVehicleTyresCanBurst() return bool(Car.canBurst) end
function SetVehicleTyresCanBurst(_, on) Car.canBurst = yes(on) end
function DoesExtraExist(_, id) return bool(Car.extras[id] ~= nil) end
function IsVehicleExtraTurnedOn(_, id) return bool(Car.extras[id]) end
function SetVehicleExtra(_, id, off) Car.extras[id] = not yes(off) end
function IsVehicleTyreBurst(_, i, rim) return bool(Car.burst[i] and (not yes(rim) or Car.burst[i] == 2)) end
function SetVehicleTyreBurst(_, i, rim) Car.burst[i] = (yes(rim) or Car.burst[i] == 2) and 2 or 1 end
function SetVehicleTyreFixed(_, i) Car.burst[i] = nil end
function GetVehicleNumberOfWheels() return 4 end
function GetVehicleWheelHealth(_, i) return Car.wheelHealth[i] end
function SetVehicleWheelHealth(_, i, health) Car.wheelHealth[tonumber(i)] = health end
function IsVehicleWheelBrokenOff(_, i) return bool(Car.off[i]) end
function BreakOffVehicleWheel(_, i) Car.off[i], Car.burst[i] = true, 2 end
function RollUpWindow() end
function IsVehicleWindowIntact(_, i) return bool(not Car.windows[i]) end
function RemoveVehicleWindow(_, i) Car.windows[tonumber(i)] = true end
SmashVehicleWindow = RemoveVehicleWindow
function GetIsDoorValid(_, i) return bool(i < 6) end
function IsVehicleDoorDamaged(_, i) return bool(Car.doors[i]) end
function SetVehicleDoorBroken(_, i) Car.doors[i] = true end
function GetVehicleDoorAngleRatio() return 0.0 end
function SetVehicleDoorShut() end
function IsVehicleAConvertible() return false end
function IsVehicleNeonLightEnabled(_, i) return bool(Car.neon[i + 1]) end
function SetVehicleNeonLightEnabled(_, i, on) Car.neon[i + 1] = yes(on) end
function GetVehicleNeonLightsColour() return table.unpack(Car.neonColour) end
function SetVehicleNeonLightsColour(_, r, g, b) Car.neonColour = { r, g, b } end
function GetVehicleTyreSmokeColor() return table.unpack(Car.smoke) end
function SetVehicleTyreSmokeColor(_, r, g, b) Car.smoke = { r, g, b } end
function GetVehicleMod(_, slot)
    if TOGGLES[slot] then return Car.toggles[slot] and 0 or -1 end
    return Car.mods[slot] or -1
end
function SetVehicleMod(_, slot, part, custom)
    if TOGGLES[slot] then Car.toggles[slot] = part >= 0 return end
    if slot ~= 48 or not Car.painted then Car.mods[slot] = part end
    if slot == 23 or slot == 24 then Car.variation[slot] = yes(custom) end
end
function IsToggleModOn(_, slot) return bool(Car.toggles[slot]) end
function ToggleVehicleMod(_, slot, on) Car.toggles[slot] = yes(on) end
function GetVehicleModVariation(_, slot) return bool(Car.variation[slot]) end
function GetVehicleLivery() return Car.livery end
function SetVehicleLivery(_, livery) if Car.painted then Car.livery = livery end end
function GetVehicleRoofLivery() return Car.roofLivery end
function SetVehicleRoofLivery(_, livery) Car.roofLivery = livery end

---The car as short texts, so that two cars can be compared.
function Describe()
    local function on(list)
        local out = {}
        for id = 0, 49 do
            if list[id] and list[id] ~= -1 then out[#out + 1] = ('%s=%s'):format(id, list[id]) end
        end
        return table.concat(out, ' ')
    end
    local function rgb(colour) return colour and table.concat(colour, ',') or 'none' end
    return {
        plate = Car.plate:match('^%s*(.-)%s*$'), mods = on(Car.mods), toggles = on({ [17] = Car.toggles[17] or nil, [18] = Car.toggles[18] or nil,
            [19] = Car.toggles[19] or nil, [20] = Car.toggles[20] or nil, [21] = Car.toggles[21] or nil, [22] = Car.toggles[22] or nil }),
        front = Car.variation[23] or false, back = Car.variation[24] or false, extras = on(Car.extras), burst = on(Car.burst), off = on(Car.off),
        windows = on(Car.windows), doors = on(Car.doors), neon = json.encode(Car.neon), neonColour = rgb(Car.neonColour), smoke = rgb(Car.smoke),
        colours = rgb(Car.colours), custom = rgb(Car.custom1) .. ' ' .. rgb(Car.custom2), extra = rgb(Car.extra), paint = rgb(Car.paint), xenon = rgb(Car.xenon),
        livery = Car.livery, roofLivery = Car.roofLivery, canBurst = Car.canBurst, drift = Car.drift, wheels = Car.wheelHealth[1],
        tint = Car.numbers.WindowTint or -1, body = Car.numbers.BodyHealth or 1000.0, fuel = Car.numbers.FuelLevel or 65.0,
        interior = Car.numbers.InteriorColor or 0, dashboard = Car.numbers.DashboardColor or 0,
    }
end
