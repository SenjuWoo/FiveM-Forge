-- Hold the key, move the mouse or a stick, let go. A short press leaves the wheel open for a click or a number key.
-- Each field does one thing:
--   command = 'e sit'                 runs a command, as if the player had typed it
--   event = 'garage:open'             TriggerEvent on this client; args = { ... } goes along
--   server = 'taxi:call'              TriggerServerEvent; the server has to check who asks
--   items = { ... }                   opens a wheel of its own
-- show(ped) may hide a field: return false when it makes no sense right now. Up to eight fields look good, seven with a way back.
---@class WheelItem
---@field label string
---@field icon string a name from web/kit/icons.js; `fivemforge ui icons <word>` finds more
---@field command string?
---@field event string?
---@field server string?
---@field args any
---@field items WheelItem[]?
---@field show (fun(ped: integer): boolean)?

---@param ped integer
local function driving(ped) return IsPedInAnyVehicle(ped, false) end

---@type WheelItem[]
Config.Wheel = {
    { label = 'Vehicle', icon = 'car', show = driving, items = {
        { label = 'Engine', icon = 'engine', event = '{{name}}:engine' },
        { label = 'Lock', icon = 'lock', event = '{{name}}:doorLock' },
        { label = 'Doors', icon = 'car-garage', event = '{{name}}:doors' },
        { label = 'Lights', icon = 'bulb', event = '{{name}}:lights' },
    } },
    { label = 'Gestures', icon = 'mood-happy', items = {
        { label = 'Wave', icon = 'hand-stop', event = '{{name}}:gesture', args = 'wave' },
        { label = 'Clap', icon = 'hand-click', event = '{{name}}:gesture', args = 'clap' },
        { label = 'Shrug', icon = 'help-circle', event = '{{name}}:gesture', args = 'shrug' },
        { label = 'Salute', icon = 'shield-star', event = '{{name}}:gesture', args = 'salute' },
    } },
    { label = 'Map', icon = 'map-2', event = '{{name}}:map' },
    { label = 'Hands up', icon = 'hand-stop', event = '{{name}}:gesture', args = 'hands' },
    { label = 'Waypoint off', icon = 'map-pin', event = '{{name}}:noWaypoint', show = function() return IsWaypointActive() end },
    { label = 'Stop', icon = 'player-stop', event = '{{name}}:stop' },
}
