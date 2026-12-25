-- Says beforehand what a script of this server is about to do to a player.
--   Exempt(src, 'teleport', 3000)
--   exports['{{name}}']:exempt(src, 'health')          from another resource
-- Whoever checks players listens on the server:
--   AddEventHandler('{{name}}:exempt', function(src, what, on, ms) end)

---@alias ExemptKind 'teleport'|'noclip'|'health'|'invisible'|'vehicle'|'weapon'|'explosion'|'model'
local KINDS <const> = { teleport = true, noclip = true, health = true, invisible = true, vehicle = true, weapon = true, explosion = true, model = true }
local LONGEST <const> = 30000 -- ms; for more, call again before it ends

local ends = {} ---@type table<integer, table<ExemptKind, integer>> player -> kind -> game timer

---@param src integer
---@param what ExemptKind
---@param ms integer? 3000 when left out
function Exempt(src, what, ms)
    if not KINDS[what] then error(('no such exemption: %s'):format(what), 2) end
    if not DoesPlayerExist(src) then return end

    ms = math.min(ms or 3000, LONGEST)
    local mine = ends[src] or {}
    ends[src] = mine
    local till = GetGameTimer() + ms
    if mine[what] and mine[what] >= till then return end

    mine[what] = till
    TriggerEvent('{{name}}:exempt', src, what, true, ms)
    SetTimeout(ms, function()
        if ends[src] ~= mine or mine[what] ~= till then return end -- the player left, or a later call lasts longer
        mine[what] = nil
        TriggerEvent('{{name}}:exempt', src, what, false, 0)
    end)
end

exports('exempt', Exempt)

AddEventHandler('playerDropped', function() ends[source] = nil end)
